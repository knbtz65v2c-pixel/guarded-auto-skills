"""Guard hook of the Guarded Auto Skills plugin.

The plugin registers: PreToolUse (Bash) - destructive commands and the repeat of a command after a sandbox refusal are refused;
PostToolUse and PostToolUseFailure (Bash) - a sandbox refusal is recorded; UserPromptSubmit - short reminders;
SessionStart - the session note with the CTL-008 reminder.
"""
import datetime as dt
import fcntl
import fnmatch
import functools
import hashlib
import hmac
import json
import os
import re
import shlex
import sys
import threading
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = Path(os.environ.get("GUARDED_AUTO_SKILLS_HOOK_LOG", HERE / "state" / "guard_hooks.jsonl"))
OBSERVATION_LOG = Path(os.environ.get(
    "GUARDED_AUTO_SKILLS_OBSERVATION_LOG", HERE / "state" / "guard_observations.jsonl"))
DIAGNOSTIC_LOG = Path(os.environ.get(
    "GUARDED_AUTO_SKILLS_DIAGNOSTIC_LOG", HERE / "state" / "guard_diagnostics.jsonl"))
REFUSAL_LEDGER = Path(os.environ.get(
    "GUARDED_AUTO_SKILLS_REFUSAL_LEDGER", HERE / "state" / "guard_refusals.jsonl"))
INSTALL_KEY = Path(os.environ.get("GUARDED_AUTO_SKILLS_INSTALL_KEY", REFUSAL_LEDGER.parent / "install_key"))
CONTROL_CATALOG = Path(os.environ.get("GUARDED_AUTO_SKILLS_CONTROLS", HERE / "guard_core" / "controls_v1.json"))
MODE = os.environ.get("GUARDED_AUTO_SKILLS_MODE", "enforce").strip().lower()
SANDBOX_REPEAT_MODE = os.environ.get("GUARDED_AUTO_SKILLS_SANDBOX_REPEAT_MODE", "enforce").strip().lower()
DISABLED_CONTROLS = {item.strip().upper() if item.strip().casefold().startswith("ctl-") else item.strip().casefold()
                     for item in os.environ.get("GUARDED_AUTO_SKILLS_DISABLED_CONTROLS", "").split(",")
                     if item.strip()}
RULE_CONTROL_IDS = {
    "automation": "CTL-001", "change": "CTL-002", "delivery": "CTL-003",
    "history": "CTL-004", "math": "CTL-005", "sources": "CTL-006",
    "closure": "CTL-007", "retry": "CTL-008",
}

CLOSURE_SUBJECT = (
    r"(?:\b(?:project|review|acceptance|criteria|deliverable)\b|"
    r"(?:проект|при[её]мк|ревью|проверк|критери|верс))"
)
CLOSURE_SIGNAL = (
    r"(?:\b(?:again|endless|stuck|loop|not accepted|keep changing|new findings|third round)\b|"
    r"(?:по кругу|снова|опять|не (?:заверш|закон|принят)|не конча|"
    r"нов(?:ые|ых) (?:замечан|блокер)|третий раунд|кажд(?:ый|ую) раунд))"
)
RETRY_ACTION = (
    r"(?:\b(?:re-?try|re-?run|repeat|(?:try|run|do|start|launch)(?: \w+){0,2} again|once more|one more time)\b|"
    r"(?:повтор|перезапус|(?:запуст|выполн|прогон|сдела)\w*(?: \w+){0,2} (?:ещё раз|еще раз|снова|заново)|"
    r"попробу\w*(?: \w+){0,2} (?:ещё раз|еще раз|снова|заново)))"
)
RETRY_FAILURE = (
    r"(?:\b(?:fail(?:ed|s|ure|ing)?|errors?|crash(?:ed|es)?|denied|same command|same action|same result)\b|"
    r"(?:ошиб|сбо[йя]|упал|отказ|ту же команду|то же действие|тот же результат|та же ошибка))"
)
CLOSURE_PATTERN = re.compile(
    rf"(?:{CLOSURE_SUBJECT}.{{0,100}}{CLOSURE_SIGNAL}|"
    rf"{CLOSURE_SIGNAL}.{{0,100}}{CLOSURE_SUBJECT})",
    re.I | re.S,
)
RETRY_PATTERN = re.compile(
    rf"(?:{RETRY_ACTION}.{{0,60}}{RETRY_FAILURE}|"
    rf"{RETRY_FAILURE}.{{0,60}}{RETRY_ACTION})",
    re.I | re.S,
)
LOCAL_RULE_TOKENS = {
    "closure": (re.compile(CLOSURE_SUBJECT, re.I), re.compile(CLOSURE_SIGNAL, re.I), 100),
    "retry": (re.compile(RETRY_ACTION, re.I), re.compile(RETRY_FAILURE, re.I), 60),
}

PROMPT_RULES = (
    (
        "sources",
        re.compile(r"\b(audit|research|source|citation|evidence|verify|fact[- ]?check)\b|"
                   r"аудит|исслед|источник|цитат|доказательств|проверк.{0,8}факт", re.I),
        'Sources: separate observation from inference, check the primary source and its date, keep a claim-to-evidence link; do not present what is unverified as established. Skills: guarded-auto-skills:report-from-ledger, guarded-auto-skills:research-report-compliance.',
    ),
    (
        "math",
        re.compile(r"\b(math|formula|equation|theorem|proof|statistic|p[- ]?value)\b|"
                   r"матем|формул|уравнен|теорем|доказ|статист|расч[её]т", re.I),
        'Math: before running, write down the formula, its units and the denominator; then recompute the key number independently and attack the result for leakage and overfitting. Skills: guarded-auto-skills:math-before-run, guarded-auto-skills:formula-number-legitimacy, guarded-auto-skills:derivation-self-attack, guarded-auto-skills:effective-sample-size.',
    ),
    (
        "delivery",
        re.compile(r"\b(plan|roadmap|deliverable|dependency|milestone|complete|finish)\b|"
                   r"план|дорожн.{0,5}карт|результат|зависимост|этап|полнот|заверш", re.I),
        'Completeness: fix the scope, the required outputs and the closure criteria; check dependencies for cycles and check the final answer against every item of the task. Skills: guarded-auto-skills:work-scope-guard, guarded-auto-skills:research-implantation-completeness, guarded-auto-skills:report-from-ledger.',
    ),
    (
        "closure",
        CLOSURE_PATTERN,
        'Closure: freeze the version and scope and a finite set of acceptance criteria. Within that version every cycle must reduce a measure (open blockers, failing fixed checks, contradictions); treat a new requirement as a scope change or the next version instead of reopening the current one again and again. When the measure is zero, accept the current version and keep improvements in a separate backlog.',
    ),
    (
        "retry",
        RETRY_PATTERN,
        'Repeating a failure: do not repeat the same action after the same result without a witness of novelty - a change of state or environment, new evidence or a new hypothesis. Without one, stop repeating and escalate the cause; with one, record it before running.',
    ),
    (
        "change",
        re.compile(r"\b(fix|implement|edit|change|patch|refactor|commit|merge)\b|"
                   r"исправ|реализ|внес.{0,5}измен|правк|патч|рефактор|коммит|слиян", re.I),
        "Change: first read the current state and the diff, keep other people's edits, make the minimal change, then show verifiable test evidence. Skills: guarded-auto-skills:safe-code-change, guarded-auto-skills:test-proves-property, guarded-auto-skills:git-parallel-sessions.",
    ),
    (
        "automation",
        re.compile(r"\b(hook|automation|skill hint|oauth|configuration)\b|"
                   r"хук|автоматизац|подсказк.{0,8}навык|аутентификац|конфигурац", re.I),
        'Automation: configuration is not activation - check the actual loading, the log and a new session. A failure of an external check or of authentication must be visible and fail-open. Skills: guarded-auto-skills:silent-failure-diagnosis, guarded-auto-skills:live-restart-verification, guarded-auto-skills:skill-visibility-check.',
    ),
    (
        "history",
        re.compile(r"\b(?:transcripts?|memory|error corpus|anti[- ]?skills?|lessons? learned)\b|"
                   r"\b(?:history|log|register|corpus|list) of (?:\w+ )?(?:errors|mistakes|failures|incidents)\b|"
                   r"\b(?:past|previous|earlier|recurring|repeated) (?:errors|mistakes|failures|incidents)\b|"
                   r"истори.{0,12}ошиб|(?:реестр|журнал|список|корпус|перечень)\w*(?: \w+){0,2} ошиб|"
                   r"(?:прошл|прежн|предыдущ|повторяющ|старых)\w* ошиб|транскрипт|памят|антинавык", re.I),
        'Error history is incomplete: keep the origin and status of each case, do not read a missing record as a missing error, and do not turn a single episode into a universal ban. Skills: guarded-auto-skills:measure-corpus-norm, guarded-auto-skills:instrument-calibration.',
    ),
)

WORK_ANCHOR = re.compile(
    r"\b(?:code(?:base)?|source code|repo(?:s|sitory|sitories)?|git(?:hub|lab)?|pull requests?|merge requests?|PRs?"
    r"|diffs?|bugs?|tests|unit tests?|test suites?|failing tests?|pytest|jest|scripts?|functions?|modules?|APIs?"
    r"|endpoints?|SDKs?|CLI|JSON|YAML|SQL|databases?|regex(?:es)?|compil(?:er|ers|e|ed|ing|ation)|runtime"
    r"|servers?|backend|frontend|docker|kubernetes|k8s|npm|pip|stack ?traces?|tracebacks?|exceptions?|segfaults?"
    r"|stderr|stdout|exit codes?|logs|log files?|plugins?|system prompts?|LLMs?|datasets?|data ?sets?|data"
    r"|dataframes?|jupyter|pandas|numpy|experiments?|hypothes[ie]s|benchmarks?|metrics?|regressions?"
    r"|statistical|arxiv|DOI|preprints?|literature review|peer review|command line|terminal|shell|bash|zsh|CI"
    r"|CI/CD|pipelines?|deploy\w*|staging|production|files?|directory|directories|config|merge conflicts?|rebase"
    r"|lint\w*|type ?check\w*|refactor\w*|clusters?|commit hash|code review)\b"
    r"|\b(?:код\w*|исходник\w*|репозитор\w*|\bгит\b|коммит\w*|пул+-?реквест\w*|мерж\w*|\bбаг\w*|тест(?:ы|ов|ам|ами|ах)\b"
    r"|юнит-тест\w*|автотест\w*|скрипт\w*|функци\w*|модул\w*|\bапи\b|эндпоинт\w*|баз\w* данных|\bбд\b|регулярк\w*"
    r"|компил\w*|сервер\w*|бэкенд\w*|фронтенд\w*|докер\w*|стектрейс\w*|трейсбек\w*|\bлог(?:и|ов|ах|ам)\b|лог-файл\w*"
    r"|плагин\w*|промпт\w*|нейросет\w*|датасет\w*|данн(?:ые|ых|ым|ыми)\b|эксперимент\w*|гипотез\w*"
    r"|метрик\w*|выборк\w*|регресси\w*|статистическ\w*|терминал\w*|консол\w*|командн\w* строк\w*|пайплайн\w*"
    r"|деплой\w*|продакшн\w*|файл\w*|конфиг(?:а|е|и|у|ом|ов|ах)?\b|рефактор\w*|линтер\w*|кластер\w*|ревью кода)", re.I)
REMINDER_STRONG = {
    "automation": re.compile(r"\b(?:automation|oauth|skill hints?|hooks? (?:config\w*|settings?|scripts?|events?))\b"
                             r"|автоматизац|аутентификац|подсказк.{0,8}навык|хук\w* (?:конфиг|настро|событи)", re.I),
    "change": re.compile(r"\brefactor|\bcommit(?:s|ted)?\b(?! to\b)|рефактор|коммит", re.I),
    "delivery": re.compile(r"\b(?:roadmaps?|deliverables?|dependencies|milestones|acceptance criteria|scope)\b"
                           r"|дорожн.{0,5}карт|зависимостям\w*|критери\w* при[её]мк", re.I),
    "closure": re.compile(r"\b(?:acceptance criteria|deliverables?|reviews?|reviewers?|iterations?)\b"
                          r"|критери\w* при[её]мк|ревью|рецензи|итераци", re.I),
    "retry": re.compile(r"\b(?:crash(?:ed|es)?|denied|exit code|exceptions?|timed? ?out|errors? out|errored|"
                        r"re-?run\w*|restart\w*|relaunch\w*|same (?:command|action|"
                        r"result|failure|error))\b|сбо[йя]|ту же команду|то же действие|тот же результат"
                        r"|та же ошибка|тайм-?аут|отказано в доступе|(?:пере)?запуст\w*|прогон\w*|упал\w* с ошибк", re.I),
    "sources": re.compile(r"\b(?:fact[- ]?check\w*|primary sources?|(?:verify|check|cite|validate|audit)\w* (?:the |all |"
                          r"these |its |each |your )?(?:\w+ )?sources)\b|первоисточник|провер\w* (?:все |эти )?источник(?:и|ов)\b",
                          re.I),
    "math": re.compile(r"\b(?:p[- ]?values?|(?:check|verify|validate|derive|prove)\w* (?:the |this |my |a |your )?"
                       r"(?:formulas?|derivations?|statistics|statistical \w+|calculations?|equations?|proofs?))\b"
                       r"|провер\w* (?:эту |мою |эти )?(?:формул|статистик|расч[её]т|вывод|доказательств)", re.I),
    "history": re.compile(r"\b(?:error corpus|anti[- ]?skills?|lessons? learned|(?:session|chat|conversation) transcripts?"
                          r"|(?:history|log|register|corpus|list) of (?:\w+ )?(?:errors|mistakes|failures|incidents)"
                          r"|(?:past|previous|earlier|recurring|repeated) (?:errors|mistakes|failures|incidents)"
                          r"|transcripts? of (?:my|our|the|past|previous) (?:\w+ )?(?:errors|mistakes|failures))\b"
                          r"|истори.{0,12}ошиб|(?:реестр|журнал|список|корпус|перечень)\w*(?: \w+){0,2} ошиб"
                          r"|(?:прошл|прежн|предыдущ|повторяющ|старых)\w* ошиб|антинавык|транскрипт\w* (?:сесси|чат|диалог)",
                          re.I),
}


CODE_TOKEN = re.compile(
    r"`|\w+\(\)|(?<!\S)--?[a-z][\w-]*|\b[a-z0-9]+_[a-z0-9_]+\b|\b[a-z]+[A-Z][A-Za-z0-9]*\b"
    r"|[\w.-]+/[\w./-]+|\b[\w-]+\.(?:py|js|ts|tsx|jsx|go|rs|java|kt|rb|php|sh|zsh|c|cc|cpp|h|hpp|cs|swift|json|ya?ml"
    r"|toml|ini|cfg|md|txt|csv|tsv|sql|ipynb|lock|html|css|scss|xml)\b")


def _work_context(name, prompt):
    strong = REMINDER_STRONG.get(name)
    return ((strong is not None and strong.search(prompt) is not None) or WORK_ANCHOR.search(prompt) is not None
            or CODE_TOKEN.search(prompt) is not None)


_FAST_ALPHABET_OUTSIDE = re.compile(r"[^\x00-\x7f\u0400-\u045f]")
_FAST_SIMPLE_PATTERNS = {
    name: re.compile(pattern.pattern, pattern.flags & ~re.I)
    for name, pattern, _ in PROMPT_RULES if name not in LOCAL_RULE_TOKENS
}

_FAST_PAIR_PATTERNS = {
    name: re.compile(pattern.pattern, pattern.flags & ~re.I)
    for name, pattern, _ in PROMPT_RULES if name in LOCAL_RULE_TOKENS
}
_FAST_PAIR_TOKENS = {
    name: (re.compile(left.pattern, left.flags & ~re.I),
           re.compile(right.pattern, right.flags & ~re.I), gap)
    for name, (left, right, gap) in LOCAL_RULE_TOKENS.items()
}


def _prompt_matches(prompt):
    lowered = (prompt.lower() if len(prompt) > 4096
               and _FAST_ALPHABET_OUTSIDE.search(prompt) is None else None)
    result = []
    for name, pattern, message in PROMPT_RULES:
        if not _rule_enabled(name):
            continue
        if lowered is not None and name in _FAST_SIMPLE_PATTERNS:
            matches = _FAST_SIMPLE_PATTERNS[name].search(lowered) is not None
        elif lowered is not None and name in _FAST_PAIR_PATTERNS:
            matches = _prompt_rule_matches(name, _FAST_PAIR_PATTERNS[name], lowered,
                                           token_spec=_FAST_PAIR_TOKENS[name])
        else:
            matches = _prompt_rule_matches(name, pattern, prompt)
        if matches and _work_context(name, prompt):
            result.append((name, message))
    return result


ENVIRONMENT_SCOPE_CONTEXT = (
    ' A sandbox refusal (sandbox_apply: Operation not permitted, exit code 71) speaks only about the attempt where it happened and the environment it ran in; another host, executor, permission mode or profile stays unknown until it gives its own evidence. This is not permission to get around a refusal by switching environment, raising permissions or weakening protection.'
)

SESSION_CONTEXT = (
    'Guarded Auto Skills is on in this session. Its prompt reminders are advisory: they ask for a check and do not replace it. Its guard refuses only the listed destructive Bash commands; it is not a full safety boundary and does not catch every mistake.'
)
RETRY_SESSION_CONTEXT = (
    ' Repeating a failed action (CTL-008): repeat it unchanged only after an explicit change of state or environment, new evidence or a new hypothesis.'
)

DISPLAY_COMMANDS = {"cat", "echo", "grep", "head", "less", "more", "printf", "rg", "sed", "tail", "awk",
                    "python", "python3", "perl", "ruby"}
SHELLS = {"bash", "dash", "sh", "zsh", "ksh", "fish", "mksh", "yash", "ash", "tcsh", "csh"}
STDIN_FILES = frozenset(("/dev/stdin", "-", "/dev/fd/0"))
FD_FILE = re.compile(r"/(?:dev|proc/self)/fd/\d+")


def _is_stdin_file(name):
    return name in STDIN_FILES or bool(FD_FILE.fullmatch(name))
SANDBOX_REFUSAL_RULE = "sandbox-apply-exit-71-repeat"
SANDBOX_REFUSAL_INCIDENT = "sandbox-refusal-repeat"
SANDBOX_DIAGNOSTIC = re.compile(r"\bsandbox_apply\s*:\s*Operation not permitted\b", re.I)
EXIT_71 = re.compile(r"\b(?:exit(?:ed)?(?:\s+with)?(?:\s+code)?|exit_code)\s*[:=]?\s*71\b", re.I)
EXIT_ANY = re.compile(r"\b(?:exit(?:ed)?(?:\s+with)?(?:\s+code)?|exit_code|return(?:ed)?\s+code)\s*[:=]?\s*(\d+)\b", re.I)
PAYLOAD_START_MARKER = re.compile(
    r"(?m)^\s*(?:\[(?:payload|tests?)\]\s*)?"
    r"(?:payload|tests?)_(?:started|begin)\b",
    re.I,
)


def _write_json(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _prompt_rule_matches(name, pattern, prompt, *, token_spec=None):
    if token_spec is None:
        token_spec = LOCAL_RULE_TOKENS.get(name)
    if token_spec is None or len(prompt) <= 4096:
        return pattern.search(prompt) is not None
    left_pattern, right_pattern, _ = token_spec
    first_left = left_pattern.search(prompt)
    if first_left is None:
        return False
    first_right = right_pattern.search(prompt)
    if first_right is None:
        return False

    def matches_window(start, end):
        match = pattern.search(prompt, start, end)
        return match is not None and (end == len(prompt) or match.end() < end)

    left_anchors = re.compile(rf"(?={left_pattern.pattern})", left_pattern.flags)
    right_anchors = re.compile(rf"(?={right_pattern.pattern})", right_pattern.flags)
    left_iter = left_anchors.finditer(prompt, first_left.start())
    right_iter = right_anchors.finditer(prompt, first_right.start())
    while True:
        if next(left_iter, None) is None:
            anchor_pattern, first = left_anchors, first_left
            break
        if next(right_iter, None) is None:
            anchor_pattern, first = right_anchors, first_right
            break
    window_start = window_end = None
    for anchor in anchor_pattern.finditer(prompt, first.start()):
        start = max(0, anchor.start() - 512)
        end = min(len(prompt), anchor.start() + 513)
        if window_start is None:
            window_start, window_end = start, end
        elif start <= window_end:
            window_end = max(window_end, end)
        else:
            if matches_window(window_start, window_end):
                return True
            window_start, window_end = start, end
    return window_start is not None and matches_window(window_start, window_end)


def _append_journal(path, line):
    try:
        from guard_core.journal import append_line
    except Exception as exc:
        try:
            message = f"guard_hook: journal helper unavailable ({type(exc).__name__}); not appended to {Path(path).name}"
            breaks = dict.fromkeys(map(ord, "\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"), " ")
            sys.stderr.write(message.translate(breaks)[:299] + "\n")
        except Exception:
            pass
        return
    try:
        append_line(Path(path), line)
    except OSError as exc:
        if os.path.islink(path):
            raise LogPathIsLink(exc.errno, "log path is a link") from None
        raise


DIAGNOSTIC_FIELD_KEYS = ("error_module", "error_frame_found", "error_frame_function", "error_frame_line",
                         "python_version")
_FIELD_MODULE = re.compile(r"[A-Za-z0-9_.]{1,100}")
_FIELD_FUNCTION = re.compile(r"[A-Za-z0-9_<>]{1,80}")


def _exception_fields(exc):
    version = "%d.%d.%d" % tuple(sys.version_info[:3])
    try:
        module = getattr(type(exc), "__module__", None)
        fields = {"python_version": version, "error_frame_found": False,
                  "error_module": module if isinstance(module, str) and _FIELD_MODULE.fullmatch(module) else "unknown"}
        own, tb = None, getattr(exc, "__traceback__", None)
        while tb is not None:
            if tb.tb_frame.f_globals is globals():
                own = tb
            tb = tb.tb_next
        if own is not None:
            name = own.tb_frame.f_code.co_name
            fields.update(error_frame_found=True,
                          error_frame_function=name if isinstance(name, str) and _FIELD_FUNCTION.fullmatch(name)
                          else "unknown",
                          error_frame_line=max(0, int(own.tb_lineno or 0)))
        return fields
    except Exception:
        return {"python_version": version, "error_module": "unknown", "error_frame_found": False}


class LogPathIsLink(OSError):
    pass


def _diagnostic(kind, *, observed_at=None, error_type=None, fields=None, fail_mode="open"):
    try:
        DIAGNOSTIC_LOG.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "at": observed_at or dt.datetime.now(dt.timezone.utc).isoformat(),
            "kind": kind,
            "source": "guard_hook",
            "fail_mode": fail_mode,
        }
        if error_type:
            row["error_type"] = error_type
        if isinstance(fields, dict):
            for key in DIAGNOSTIC_FIELD_KEYS:
                if isinstance(fields.get(key), (str, int, bool)):
                    row[key] = fields[key]
        _append_journal(DIAGNOSTIC_LOG, json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    except Exception:
        # Diagnostics are best-effort. A logging failure must not invalidate a decision.
        pass


def _input_chars(event):
    if event.get("hook_event_name") == "UserPromptSubmit":
        return len(str(event.get("prompt", "")))
    return len(json.dumps(event.get("tool_input", {}), ensure_ascii=False, sort_keys=True))


_INSTALL_KEY = {}


def _install_key(create=True):
    if "key" in _INSTALL_KEY:
        return _INSTALL_KEY["key"]
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(INSTALL_KEY, os.O_RDONLY | nofollow)
    except FileNotFoundError:
        if not create:
            return None
        value = os.urandom(32).hex().encode("ascii")
        temp = INSTALL_KEY.with_name(".install_key.%d.%s.tmp" % (os.getpid(), os.urandom(4).hex()))
        try:
            INSTALL_KEY.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
        except OSError as exc:
            _diagnostic("install_key_write_error", error_type=type(exc).__name__)
            return None
        try:
            try:
                if os.write(descriptor, value) != len(value):
                    raise OSError("short install-key write")
            finally:
                os.close(descriptor)
            os.link(temp, INSTALL_KEY, follow_symlinks=False)
        except FileExistsError:
            return _install_key(False)
        except OSError as exc:
            _diagnostic("install_key_write_error", error_type=type(exc).__name__)
            return None
        finally:
            try:
                os.unlink(temp)
            except OSError as exc:
                _diagnostic("install_key_write_error", error_type=type(exc).__name__)
        _INSTALL_KEY["key"] = value
        return value
    except OSError as exc:
        _diagnostic("install_key_read_error", error_type=type(exc).__name__)
        return None
    try:
        data = os.read(descriptor, 129).strip()
    except OSError as exc:
        _diagnostic("install_key_read_error", error_type=type(exc).__name__)
        return None
    finally:
        os.close(descriptor)
    if not re.fullmatch(rb"[0-9a-f]{64}", data):
        _diagnostic("install_key_invalid", error_type="format")
        return None
    _INSTALL_KEY["key"] = data
    return data


def _keyed(value, create=True):
    if value in (None, ""):
        return None
    key = _install_key(create)
    if key is None:
        return None
    return hmac.new(key, str(value).encode("utf-8", "replace"), hashlib.sha256).hexdigest()


def _record(event, rules, decision, started_at=None):
    try:
        observed_at = dt.datetime.now(dt.timezone.utc).isoformat()
        latency_ms = max(0.0, (time.perf_counter() - started_at) * 1000) if started_at is not None else 0.0
        size = _input_chars(event)
        control_ids = _control_ids(rules)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "at": observed_at,
            "event": event.get("hook_event_name", "unknown"),
            "decision": decision,
            "rules": list(rules),
            "control_ids": control_ids,
            "input_chars": size,
            "latency_ms": latency_ms,
            "session_id": event.get("session_id"),
            "turn_id": event.get("turn_id"),
            "tool_id": event.get("tool_name"),
            "event_fields": sorted(k for k in event if isinstance(k, str) and re.fullmatch(r"[a-z_]{1,40}", k))[:40],
            "outcome": "blocked" if decision == "deny" else "allowed",
            "override": False,
            "verdict": "unknown",
        }
        _append_journal(LOG, json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    except Exception as exc:
        _diagnostic("hook_telemetry_error", error_type=type(exc).__name__)
        return
    try:
        from guard_core.observations import (append_observations, build_observations,
                                             control_refs_for_rules)
        refs = control_refs_for_rules(
            CONTROL_CATALOG, rules, disabled=DISABLED_CONTROLS,
            source="guard_hook", diagnostics=DIAGNOSTIC_LOG,
            observed_at=observed_at,
        )
        if event.get("hook_event_name") == "UserPromptSubmit":
            raw = str(event.get("prompt", ""))
        else:
            raw = json.dumps(event.get("tool_input", {}), ensure_ascii=False, sort_keys=True)
        canonical_decision = {"deny": "block", "shadow": "check"}.get(decision, decision)
        rows = build_observations(
            event=event, control_refs=refs, raw_input=raw, input_key=_install_key(),
            decision=canonical_decision,
            outcome="blocked" if decision == "deny" else "allowed",
            latency_ms=latency_ms, observed_at=observed_at,
        )
        append_observations(OBSERVATION_LOG, rows)
    except Exception as exc:
        try:
            DIAGNOSTIC_LOG.parent.mkdir(parents=True, exist_ok=True)
            _append_journal(DIAGNOSTIC_LOG, json.dumps({
                "at": observed_at,
                "kind": "observation_adapter_error",
                "source": "guard_hook",
                "error_type": type(exc).__name__,
                "fail_mode": "open",
            }, ensure_ascii=False, sort_keys=True) + "\n")
        except OSError:
            pass


def _control_ids(rule_names):
    try:
        controls = json.loads(CONTROL_CATALOG.read_text(encoding="utf-8"))
        wanted = set(rule_names)
        rows = controls.get("controls")
        if not isinstance(rows, list):
            raise TypeError("controls must be a list")
        result = []
        for control in rows:
            if not isinstance(control, dict):
                continue
            matcher = control.get("matcher")
            config = matcher.get("config") if isinstance(matcher, dict) else None
            name = config.get("legacy_rule_name") if isinstance(config, dict) else None
            ident = control.get("control_id")
            if name in wanted and isinstance(ident, str) and ident not in DISABLED_CONTROLS:
                result.append(ident)
        return result
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError,
            AttributeError, RecursionError):
        return []


def _rule_enabled(rule_name):
    known_id = RULE_CONTROL_IDS.get(rule_name)
    if known_id in DISABLED_CONTROLS:
        return False
    if not DISABLED_CONTROLS:
        return True
    try:
        controls = json.loads(CONTROL_CATALOG.read_text(encoding="utf-8"))
        rows = controls.get("controls")
        if not isinstance(rows, list):
            raise TypeError("controls must be a list")
        for control in rows:
            if not isinstance(control, dict):
                continue
            matcher = control.get("matcher")
            config = matcher.get("config") if isinstance(matcher, dict) else None
            name = config.get("legacy_rule_name") if isinstance(config, dict) else None
            ident = control.get("control_id")
            if name == rule_name and isinstance(ident, str):
                return ident not in DISABLED_CONTROLS
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError,
            AttributeError, RecursionError):
        pass
    return True


SHELL_LEAD_WORDS = frozenset(("!", "{", "(", "}", ")", "if", "then", "else", "elif", "do", "while", "until"))
SHELL_FUNCTION_HEADER = re.compile(r"[A-Za-z_][\w.:-]*\(\)")
SHELL_CASE_PATTERN = re.compile(r"\(?[^()\s]*\)")


def _unwrap_segment(tokens):
    tokens = list(tokens)
    while tokens:
        head = tokens[0]
        if head in SHELL_LEAD_WORDS or SHELL_FUNCTION_HEADER.fullmatch(head):
            tokens.pop(0)
        elif head == "function" and len(tokens) > 1:
            del tokens[:2]
        elif head == "case" and "in" in tokens[1:]:
            del tokens[:tokens.index("in", 1) + 1]
        elif len(tokens) > 1 and SHELL_CASE_PATTERN.fullmatch(head):
            tokens.pop(0)
        elif head.startswith("(") and head.lstrip("("):
            tokens[0] = head.lstrip("(")
        elif re.fullmatch(r"=[A-Za-z0-9_][A-Za-z0-9_.+-]*", head):
            tokens[0] = head[1:]
        else:
            break
    while tokens and tokens[-1] in {")", "}"}:
        tokens.pop()
    if tokens:
        last = tokens[-1]
        while last.endswith(")") and last.count(")") > last.count("("):
            last = last[:-1]
        if last:
            tokens[-1] = last
        else:
            tokens.pop()
    return tokens


def _segments(command, posix=True):
    try:
        tokens = _shell_tokens(command, posix)
    except ValueError:
        return []
    result, current = [], []
    for token in tokens:
        if token in {"{", "}"} and current:
            result.append(current)
            current = []
        elif token and set(token) <= {";", "&", "|", "\n"}:
            if token == "|" and current and re.fullmatch(r"\d*>>?", current[-1]):
                current[-1] += "|"
                continue
            if current:
                result.append(current)
                current = []
        else:
            current.append(token)
    if current:
        result.append(current)
    return [s for s in (_unwrap_segment(s) for s in result) if s]


def _prog(token):
    return Path(token).name.lower() or token


SANDBOX_PROBE = {"on": False}
SANDBOX_PROBE_HIT = "sandbox-exec-invoked"


def _invokes_sandbox_exec(command):
    SANDBOX_PROBE["on"] = True
    try:
        rule = destructive_rule(command, "", 0, False)
        return rule == SANDBOX_PROBE_HIT or bool(rule and re.search(r"(?i)sandbox-exec", command))
    finally:
        SANDBOX_PROBE["on"] = False


def _response_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return "" if value is None else str(value)
    if isinstance(value, list):
        return "\n".join(_response_text(item) for item in value)
    if isinstance(value, dict):
        return "\n".join(_response_text(item) for item in value.values())
    return str(value)


def _structured_exit_codes(value, out=None):
    out = set() if out is None else out
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = re.sub(r"[^a-z]", "", str(key).lower())
            if normalized in {"exitcode", "returncode"} and str(item).strip().lstrip("-").isdigit():
                out.add(int(str(item).strip()))
            _structured_exit_codes(item, out)
    elif isinstance(value, list):
        for item in value:
            _structured_exit_codes(item, out)
    return out


def _structured_exit_71(value):
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = re.sub(r"[^a-z]", "", str(key).lower())
            if normalized in {"exitcode", "returncode"} and (item == 71 or str(item).strip() == "71"):
                return True
            if _structured_exit_71(item):
                return True
    elif isinstance(value, list):
        return any(_structured_exit_71(item) for item in value)
    return False


def _sandbox_refusal(event):
    command = str((event.get("tool_input") or {}).get("command", ""))
    if not command or not _invokes_sandbox_exec(command):
        return False
    response = event.get("error") if event.get("hook_event_name") == "PostToolUseFailure" else event.get("tool_response")
    text = _response_text(response)
    if not SANDBOX_DIAGNOSTIC.search(text) or PAYLOAD_START_MARKER.search(text):
        return False
    codes = _structured_exit_codes(response) | {int(m.group(1)) for m in EXIT_ANY.finditer(text)}
    return not codes or 71 in codes


def _command_text(event, normalized=True):
    command = str((event.get("tool_input") or {}).get("command", ""))
    return re.sub(r"\\\r?\n", "", command).strip() if normalized else command


def _command_fingerprint(event, normalized=True):
    command = _command_text(event, normalized)
    return hashlib.sha256(command.encode("utf-8", "replace")).hexdigest(), len(command)


def _optional_digest(value):
    if value in (None, ""):
        return None
    return hashlib.sha256(str(value).encode("utf-8", "replace")).hexdigest()


def _execution_scope_sha256(event):
    scope = {
        "cwd": str(event.get("cwd", "")),
        "permission_mode": str(event.get("permission_mode", "")),
    }
    encoded = json.dumps(scope, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8", "replace")).hexdigest()


def _remember_sandbox_refusal(event):
    observed_at = dt.datetime.now(dt.timezone.utc).isoformat()
    command = _command_text(event)
    response = event.get("error") if event.get("hook_event_name") == "PostToolUseFailure" else event.get("tool_response")
    response_text = _response_text(response)
    command_hmac = _keyed(command)
    if command_hmac is None:
        return False
    row = {
        "at": observed_at,
        "schema_version": 5,
        "incident_id": SANDBOX_REFUSAL_INCIDENT,
        "fingerprint": "sandbox_apply_exit_71_pre_payload",
        "status": "open",
        "command_hmac": command_hmac,
        "command_chars": len(command),
        "result_hmac": _keyed(response_text),
        "result_chars": len(response_text),
        "session_hmac": _keyed(event.get("session_id")),
        "tool_use_hmac": _keyed(event.get("tool_use_id")),
        "exit_code": 71,
        "payload_started": False,
        "retention": "indefinite",
    }
    try:
        REFUSAL_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        encoded = (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        descriptor = os.open(REFUSAL_LEDGER, os.O_RDWR | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            size = os.lseek(descriptor, 0, os.SEEK_END)
            if size:
                os.lseek(descriptor, -1, os.SEEK_END)
                if os.read(descriptor, 1) != b"\n":
                    if os.write(descriptor, b"\n") != 1:
                        raise OSError("short refusal-ledger separator append")
            if os.write(descriptor, encoded) != len(encoded):
                raise OSError("short refusal-ledger append")
        finally:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(descriptor)
        return True
    except OSError as exc:
        _diagnostic("refusal_ledger_write_error", observed_at=observed_at, error_type=type(exc).__name__)
        return False


def _remembered_sandbox_refusal(event):
    if SANDBOX_REFUSAL_RULE in DISABLED_CONTROLS:
        return False
    command_sha256, _ = _command_fingerprint(event)
    raw_command_sha256, _ = _command_fingerprint(event, False)
    execution_scope_sha256 = _execution_scope_sha256(event)
    session_sha256 = _optional_digest(event.get("session_id"))
    command_hmac, session_hmac = _keyed(_command_text(event), False), _keyed(event.get("session_id"), False)
    matched_status = None
    try:
        with REFUSAL_LEDGER.open("rb") as fh:
            for line_number, raw_line in enumerate(fh, 1):
                if not raw_line.strip():
                    continue
                if not raw_line.endswith(b"\n"):
                    _diagnostic("refusal_ledger_incomplete_line", error_type=f"line_{line_number}")
                    continue
                try:
                    row = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError,
                        RecursionError) as exc:
                    _diagnostic("refusal_ledger_invalid_line", error_type=type(exc).__name__)
                    continue
                if not isinstance(row, dict):
                    _diagnostic("refusal_ledger_invalid_row", error_type=type(row).__name__)
                    continue
                version = row.get("schema_version")
                if version == 5:
                    if (row.get("incident_id") == SANDBOX_REFUSAL_INCIDENT and command_hmac is not None
                            and session_hmac is not None and row.get("command_hmac") == command_hmac
                            and row.get("session_hmac") == session_hmac):
                        matched_status = row.get("status")
                    continue
                wanted = command_sha256 if version in (3, 4) else raw_command_sha256
                if row.get("incident_id") != SANDBOX_REFUSAL_INCIDENT or row.get("command_sha256") != wanted:
                    continue
                if version == 1:
                    same = row.get("execution_scope_sha256") == execution_scope_sha256
                else:
                    same = session_sha256 is not None and row.get("session_sha256") == session_sha256
                if same:
                    matched_status = row.get("status")
    except FileNotFoundError:
        return False
    except OSError as exc:
        _diagnostic("refusal_ledger_read_error", error_type=type(exc).__name__)
        return False
    return matched_status == "open"


WRAPPERS = {"command", "builtin", "env", "sudo", "doas", "exec", "nohup", "time", "nice", "timeout", "xargs",
            "stdbuf", "caffeinate", "unbuffer", "noglob", "nocorrect", "xcrun", "-", "arch", "taskpolicy", "chronic"}
WRAPPER_VALUE_OPTIONS = {"sudo": {"-u", "-g", "-h", "-p", "-C", "-U", "-r", "-t", "-D"}, "nice": {"-n"},
                         "env": {"-u", "-C", "-S"}, "timeout": {"-s", "-k", "--signal", "--kill-after"},
                         "xargs": {"-I", "-n", "-L", "-P", "-d", "-E", "-s", "-a"}, "exec": {"-a"},
                         "doas": {"-u", "-C"}, "caffeinate": {"-t", "-w"}, "stdbuf": {"-i", "-o", "-e"},
                         "xcrun": {"--sdk", "--toolchain", "-sdk", "-toolchain"}, "arch": {"-arch"},
                         "taskpolicy": {"-c", "-d", "-g", "-p", "-t", "-l"}}


LAUNCHER_RUN = frozenset(("poetry", "pipenv", "pdm", "rye", "hatch", "uv"))
LAUNCHER_VALUE = {"script": {"-t", "-T"}, "sandbox-exec": {"-f", "-n", "-p", "-D"},
                  "flock": {"-E", "--conflict-exit-code", "-w", "--wait", "--timeout"},
                  "run": {"--with", "--python", "-p", "--project", "--directory", "--env-file", "--group", "--extra",
                          "-e", "--env"}}


def _launcher_skip(tokens, i):
    name = _prog(tokens[i])
    if name == "coproc":
        return i + 1
    if name == "repeat" and i + 1 < len(tokens) and tokens[i + 1].isdigit():
        return i + 2
    if name == "for" and i + 2 < len(tokens) and tokens[i + 2].startswith("("):
        k = i + 2
        while k < len(tokens) and not tokens[k].endswith(")"):
            k += 1
        return k + 1
    if name in {"script", "sandbox-exec", "flock"} and not (name == "sandbox-exec" and SANDBOX_PROBE["on"]):
        k = i + 1
        while k < len(tokens) and tokens[k].startswith("-") and tokens[k] != "--":
            if tokens[k] in {"-c", "--command"} or tokens[k].startswith("--command="):
                return None
            k += 2 if tokens[k] in LAUNCHER_VALUE[name] else 1
        k += k < len(tokens) and tokens[k] == "--"
        return k + 1 if name in {"script", "flock"} else k
    if name in LAUNCHER_RUN and i + 1 < len(tokens) and tokens[i + 1] == "run":
        k = i + 2
        while k < len(tokens) and tokens[k].startswith("-") and tokens[k] != "--":
            k += 2 if tokens[k] in LAUNCHER_VALUE["run"] else 1
        return k + (k < len(tokens) and tokens[k] == "--")
    return None


def _executable_index(tokens):
    i = 0
    while i < len(tokens) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[i], re.S):
        i += 1
    for _ in range(8):
        k = _launcher_skip(tokens, i) if i < len(tokens) else None
        if k is None or k >= len(tokens):
            break
        i = k
    while i < len(tokens) and _prog(tokens[i]) in WRAPPERS:
        wrapper = _prog(tokens[i])
        i += 1
        while i < len(tokens) and (tokens[i].startswith("-") or
                                   (wrapper == "env" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[i], re.S))):
            i += 2 if tokens[i] in WRAPPER_VALUE_OPTIONS.get(wrapper, ()) else 1
        if wrapper == "timeout" and i < len(tokens):
            i += 1
    return i


RM_GLOB_LIMIT = 10000
RM_GLOB_BUDGET_S = 2.0
RM_GLOB_CHARS = "*?["
RM_FS_ROOT = Path("/")
RM_SYSTEM_ROOTS = frozenset(("/etc", "/usr", "/var", "/bin", "/sbin", "/lib", "/lib64", "/opt", "/home", "/Users",
                             "/root", "/boot", "/dev", "/proc", "/sys", "/srv", "/mnt", "/media", "/System",
                             "/Library", "/Applications", "/private", "/Volumes"))
RM_TEMP_ROOTS = ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/var/folders", "/private/var/folders")
RM_SAFE_CHARS = frozenset("._-/@%+=,:*?[]{}")
RM_PROBE_VISIBLE = ("a", "Z", "0", "_", "-", "x.y", "abc123", "Ж", "readme.md")
RM_PROBE_HIDDEN = (".a", ".config", ".Z0", ".git")
RM_PROBE_VISIBLE_CORE = ("a", "Z", "0", "x.y", "abc123", "readme.md")
RM_PROBE_HIDDEN_CORE = (".a", ".config", ".git")
RM_UNION_DEPTH = 4
RM_REDIRECT_OP = re.compile(r"\d*(>>?\|?|<<?|&>>?|<>|[<>]&)")
RM_REDIRECT_FD = re.compile(r"\d*[<>]&(\d+|-)")
RM_REDIRECT_ATTACHED = re.compile(r"\d*(>>?\|?|<|&>>?|>&)[A-Za-z0-9._/@%+=,:-]+")
class _RmState(threading.local):

    def __init__(self):
        self.deadline = None
        self.frames = ()
        self.anchors = ()

    def __getitem__(self, key):
        return getattr(self, key)

    def __setitem__(self, key, value):
        setattr(self, key, value)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def snapshot(self):
        return {"deadline": self.deadline, "frames": self.frames}


_RM_STATE = _RmState()


def _real(path):
    return Path(os.path.realpath(str(path)))


def _shell_words(command, posix):
    return list(_shell_words_cached(command, posix))


@functools.lru_cache(maxsize=64)
def _shell_words_cached(command, posix):
    # The same text is split several times while one command is read (segments, pipelines, tokens); the result
    # depends only on the text and the mode, so a long command is split once per mode. A ValueError is not cached.
    lexer = shlex.shlex(command, posix=posix, punctuation_chars=";&|\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    return tuple(lexer)


def _amp_groups(command, raw):
    spans, pos = [], 0
    for word in raw:
        while pos < len(command) and command[pos] in " \t\r":
            pos += 1
        if not command.startswith(word, pos):
            return None
        spans.append((pos, pos + len(word)))
        pos += len(word)
    groups, t = [], 0
    while t < len(raw):
        tight = t + 1 < len(raw) and spans[t][1] == spans[t + 1][0]
        if (raw[t] == "&" and groups and len(groups[-1]) == 1 and re.fullmatch(r"\d*(>>?|<)", raw[groups[-1][0]])
                and spans[groups[-1][0]][1] == spans[t][0]):
            groups[-1].append(t)
            if tight and re.fullmatch(r"\d+|-", raw[t + 1]):
                groups[-1].append(t + 1)
                t += 1
            t += 1
            continue
        if raw[t] == "&" and tight and raw[t + 1][:1] == ">":
            groups.append([t, t + 1])
            t += 2
            continue
        groups.append([t])
        t += 1
    return groups


def _split_glued_redirects(command):
    out, quote, word_start, i, depth = [], None, 0, 0, 0
    while i < len(command):
        ch = command[i]
        if quote == "'":
            quote = None if ch == "'" else quote
        elif quote == '"':
            if ch == "\\":
                out.append(command[i:i + 2])
                i += 2
                continue
            quote = None if ch == '"' else quote
        elif ch == "\\":
            out.append(command[i:i + 2])
            i += 2
            continue
        elif ch in "'\"":
            quote = ch
        elif ch == "$" and command[i + 1:i + 2] == "{":
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
        elif ch in " \t\r\n;&|()`":
            word_start = i + 1
        elif (ch in "<>" and not depth and i > word_start and command[i + 1:i + 2] != "("
              and not command[word_start:i].isdigit() and command[i - 1] not in "<>"):
            out.append(" ")
            word_start = i
        out.append(ch)
        i += 1
    return "".join(out)


def _shell_tokens(command, posix):
    command = _split_glued_redirects(command)
    try:
        raw = _shell_words(command, False)
    except ValueError:
        if not posix:
            raise
        return _shell_words(command, True)
    words = _shell_words(command, True) if posix else raw
    groups = _amp_groups(command, raw) if len(words) == len(raw) else None
    return ["".join(words[i] for i in g) for g in groups] if groups is not None else words


def _rm_norm(path):
    return unicodedata.normalize("NFC", str(path)).casefold()


class _RmProtected:

    def __init__(self, paths):
        self.ids, self.names = set(), set()
        for path in paths:
            self.names.add(_rm_norm(path))
            try:
                st = os.stat(path)
                self.ids.add((st.st_dev, st.st_ino))
            except OSError:
                pass

    def key(self, path):
        try:
            st = os.stat(path)
            if (st.st_dev, st.st_ino) in self.ids:
                return ("id", st.st_dev, st.st_ino)
        except (OSError, ValueError):
            pass
        name = _rm_norm(path)
        return ("name", name) if name in self.names else None

    def __contains__(self, path):
        return self.key(path) is not None


def _rm_safe_word(word):
    if not word or any(seq in word for seq in ("[:", "[=", "[.")):
        return False
    for i, ch in enumerate(word):
        if ch == "~":
            if i != 0 or word[1:2] not in ("", "/"):
                return False
        elif not (ch.isalnum() or ch in RM_SAFE_CHARS):
            return False
    return True


def _rm_covers(rows):
    import fnmatch
    import itertools
    probes = RM_PROBE_VISIBLE_CORE + RM_PROBE_HIDDEN_CORE
    visible, hidden = range(len(RM_PROBE_VISIBLE_CORE)), range(len(RM_PROBE_VISIBLE_CORE), len(probes))
    masks = {tuple(frozenset(i for i, name in enumerate(probes) if fnmatch.fnmatchcase(name, part)) for part in row)
             for row in rows}
    depth = len(rows[0])
    if depth > RM_UNION_DEPTH:
        return any(all(set(visible) <= m or set(hidden) <= m for m in row) for row in masks)
    for choice in itertools.product((visible, hidden), repeat=depth):
        if all(any(all(i in m for i, m in zip(path, row)) for row in masks) for path in itertools.product(*choice)):
            return True
    return False


def _rm_system_target(path):
    text = str(path)
    if any(text == t or text.startswith(t + "/") for t in RM_TEMP_ROOTS):
        return False
    parts = Path(path).parts
    if len(parts) not in (2, 3) or parts[0] != "/" or "/" + parts[1] not in RM_SYSTEM_ROOTS:
        return False
    return len(parts) == 2 or not Path(path).is_file()


def _rm_trusted_area(prefix, folder, base, written_base=None):
    texts = (str(prefix), str(folder))
    if any(text == root or text.startswith(root + "/") for text in texts for root in RM_TEMP_ROOTS):
        return True
    written_base = base if written_base is None else Path(written_base)
    written = prefix if prefix.is_absolute() else written_base / prefix
    homes = (Path.home(), _real(Path.home()))
    roots = [pair for pair, is_home in (((written_base, base), False), (homes, True))
             if _rm_bounded_root(pair[0], pair[1], homes, is_home)]
    text_ok = any(_rm_under_text(written, form) for pair in roots for form in pair)
    real_ok = any(folder == pair[1] or pair[1] in folder.parents for pair in roots)
    return text_ok and real_ok


def _rm_under_text(path, root):
    text, top = str(path), str(root)
    return text == top or text.startswith(top + "/")


def _rm_rerooted(path):
    try:
        return Path("/", *path.relative_to(RM_FS_ROOT).parts)
    except ValueError:
        return path


def _rm_bounded_root(written, real, homes, is_home=False):
    for form in (Path(written), real):
        rerooted = _rm_rerooted(form)
        if len(rerooted.parts) < 3 or any(form in home.parents for home in homes):
            return False
        if not is_home and _rm_system_target(rerooted):
            return False
        for temp in RM_TEMP_ROOTS:
            for candidate in (Path(temp), _real(temp)):
                if form == candidate or form in candidate.parents:
                    return False
    return True


def _rm_glob_static(expanded, base, protected, groups, written_base=None):
    import fnmatch
    parts = Path(expanded).parts
    k = next(i for i, part in enumerate(parts) if any(ch in part for ch in RM_GLOB_CHARS))
    prefix = Path(*parts[:k]) if k else Path(".")
    folder = _real(prefix if prefix.is_absolute() else base / prefix)
    first, rest = parts[k], [p for p in parts[k + 1:] if p != "."]
    if first.startswith("."):
        for name in (".", ".."):
            if fnmatch.fnmatchcase(name, first) and _real(folder / name) in protected:
                return "rm-recursive-broad-target"
    ascent = sum(1 for p in rest if p == ".." or (p.startswith(".") and fnmatch.fnmatchcase("..", p)))
    if ascent and any(up in protected for up in [folder, *list(folder.parents)[:ascent]]):
        return "rm-recursive-broad-target"
    if not rest and _rm_covers([(first,)]) and (_rm_system_target(prefix) or _rm_system_target(folder)):
        return "rm-recursive-broad-target"
    if folder == _real(Path.home()):
        return "rm-recursive-glob-unbounded" if rest else "rm-recursive-broad-target"
    if rest and not _rm_trusted_area(prefix, folder, base, written_base):
        return "rm-recursive-glob-unbounded"
    key = protected.key(folder)
    if key is not None:
        groups.setdefault((key, 1 + len(rest)), []).append((first, *rest))
        if not rest:
            RM_GROUP_FOLDERS[(key, 1)] = folder
    return None


RM_GROUP_FOLDERS = {}


def _rm_empties(folder, rows):
    import fnmatch
    visible = [row[0] for row in rows if not row[0].startswith(".")]
    hidden = [row[0] for row in rows if row[0].startswith(".")]
    seen = {False: 0, True: 0}
    missed = {False: False, True: False}
    try:
        with os.scandir(folder) as entries:
            for n, entry in enumerate(entries):
                if n >= RM_GLOB_LIMIT:
                    return False
                dot = entry.name.startswith(".")
                seen[dot] += 1
                if not any(fnmatch.fnmatchcase(entry.name, p) for p in (hidden if dot else visible)):
                    missed[dot] = True
    except OSError:
        return False
    return any(seen[dot] and not missed[dot] and (hidden if dot else visible) for dot in (False, True))


def _rm_glob_expand(patterns, base, protected, strict):
    import glob
    for expanded in patterns:
        pattern = expanded if Path(expanded).is_absolute() else os.path.join(glob.escape(str(base)), expanded)
        for count, match in enumerate(glob.iglob(pattern, include_hidden=True), 1):
            if count > RM_GLOB_LIMIT:
                return "rm-recursive-glob-too-wide"
            if _real(match) in protected or _real(Path(match).parent) in strict:
                return "rm-recursive-broad-target"
            if _rm_git_path(os.path.relpath(match, str(base)) if not Path(expanded).is_absolute() else match):
                return "rm-recursive-git-dir"
    return None


def _rm_brace_sequence(inner):
    m = re.fullmatch(r"(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])(?:\.\.(-?\d+))?", inner)
    if not m:
        return None
    lo, hi, step = m.group(1), m.group(2), abs(int(m.group(3) or 1)) or 1
    if lo.lstrip("-").isdigit() and hi.lstrip("-").isdigit():
        a, b = int(lo), int(hi)
        if abs(b - a) // step + 1 > RM_GLOB_LIMIT:
            raise ValueError("brace sequence too wide")
        return [str(n) for n in range(a, b + (1 if b >= a else -1), step if b >= a else -step)]
    if lo.isalpha() and hi.isalpha():
        a, b = ord(lo), ord(hi)
        return [chr(n) for n in range(a, b + (1 if b >= a else -1), step if b >= a else -step)]
    return None


def _rm_braces(word):
    depth, i = 0, 0
    while i < len(word):
        if word.startswith("${", i):
            end = word.find("}", i + 2)
            if end < 0:
                raise ValueError("unbalanced ${")
            i = end + 1
            continue
        depth += {"{": 1, "}": -1}.get(word[i], 0)
        if depth < 0:
            raise ValueError("unbalanced }")
        i += 1
    if depth:
        raise ValueError("unbalanced {")
    return _rm_brace_expand(word)


def _rm_brace_expand(word):
    depth, start = 0, None
    for i, ch in enumerate(word):
        if ch == "{" and (depth or i == 0 or word[i - 1] != "$"):
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                parts, level, last = [], 0, start + 1
                for j in range(start + 1, i):
                    level += {"{": 1, "}": -1}.get(word[j], 0)
                    if word[j] == "," and level == 0:
                        parts.append(word[last:j])
                        last = j + 1
                if not parts:
                    parts = _rm_brace_sequence(word[start + 1:i])
                    if parts is None:
                        continue
                else:
                    parts.append(word[last:i])
                out = []
                for part in parts:
                    out.extend(_rm_brace_expand(word[:start] + part + word[i + 1:]))
                    if len(out) > RM_GLOB_LIMIT:
                        raise ValueError("brace expansion too wide")
                return out
    return [word]


RM_QUOTED_LITERAL = re.compile(r"'[^']*'|\"[^\"$`\\\\]*\"")


def _rm_git_path(path):
    return any(part.casefold() == ".git" for part in Path(os.path.normpath(str(path))).parts)


def _rm_anchor_paths():
    out = set()
    for anchor in _RM_STATE["anchors"]:
        real = _real(anchor)
        out.update((real, *real.parents))
    return out


def _rm_protected_sets(cwd):
    written_base = Path(cwd or os.getcwd())
    base = _real(written_base)
    home = _real(Path.home())
    anchors = _rm_anchor_paths()
    return (written_base, base, _RmProtected({Path("/"), home, *home.parents, base, *base.parents, *anchors}),
            _RmProtected({Path("/"), home, *home.parents, *base.parents, *anchors}))


def _rm_literal_rule(paths, cwd):
    if not paths:
        return None
    _, base, protected, _ = _rm_protected_sets(cwd)
    for path in paths:
        if not path:
            continue
        if _rm_git_path(path):
            return "rm-recursive-git-dir"
        candidate = _real(Path(path) if Path(path).is_absolute() else base / path)
        if candidate in protected or _rm_system_target(path) or _rm_system_target(candidate):
            return "rm-recursive-broad-target"
    return None


def _rm_target_pairs(tokens, raw):
    out, skip, ended = [], False, False
    for token, word in zip(tokens[1:], raw[1:]):
        if skip:
            skip = False
        elif RM_REDIRECT_FD.fullmatch(word):
            continue
        elif RM_REDIRECT_OP.fullmatch(word):
            skip = True
        elif RM_REDIRECT_ATTACHED.fullmatch(word):
            continue
        elif not ended and word == "--":
            ended = True
        elif ended or not token.startswith("-"):
            out.append((token, word))
    return out


def _rm_targets(tokens, raw):
    out, skip, ended = [], False, False
    for token, word in zip(tokens[1:], raw[1:]):
        if skip:
            skip = False
        elif RM_REDIRECT_FD.fullmatch(word):
            continue
        elif RM_REDIRECT_OP.fullmatch(word):
            skip = True
        elif RM_REDIRECT_ATTACHED.fullmatch(word):
            continue
        elif not ended and word == "--":
            ended = True
        elif ended or not token.startswith("-"):
            out.append(word)
    return out


def _rm_analyse(targets, cwd, cwd_known):
    written_base = Path(cwd or os.getcwd())
    base = _real(written_base)
    home = _real(Path.home())
    anchors = _rm_anchor_paths()
    protected = _RmProtected({Path("/"), home, *home.parents, base, *base.parents, *anchors})
    strict = _RmProtected({Path("/"), home, *home.parents, *base.parents, *anchors})
    alternatives = []
    for target in targets:
        alternatives.extend(alt for alt in _rm_braces(target) if alt)
        if len(alternatives) > RM_GLOB_LIMIT:
            return "rm-recursive-unparsed-target"
    groups, patterns = {}, []
    for raw in alternatives:
        if _rm_git_path(os.path.expanduser(raw)):
            return "rm-recursive-git-dir"
        if raw in {"/", "/*", ".", "./*", "..", "../*", "~", "~/", "~/*", "*"}:
            return "rm-recursive-broad-target"
        expanded = os.path.expanduser(raw)
        if any(ch in expanded for ch in RM_GLOB_CHARS):
            if not cwd_known and not Path(expanded).is_absolute():
                return "rm-recursive-glob-cwd-unknown"
            rule = _rm_glob_static(expanded, base, protected, groups, written_base)
            if rule:
                return rule
            patterns.append(expanded)
            continue
        candidate = _real(Path(expanded) if Path(expanded).is_absolute() else base / expanded)
        if candidate in protected or _rm_system_target(expanded) or _rm_system_target(candidate):
            return "rm-recursive-broad-target"
    for rows in sorted(groups.values(), key=len):
        if _rm_covers(rows):
            return "rm-recursive-broad-target"
    for group, rows in groups.items():
        folder = RM_GROUP_FOLDERS.get(group)
        if group[1] == 1 and folder is not None and _rm_empties(folder, rows):
            return "rm-recursive-broad-target"
    return _rm_glob_expand(patterns, base, protected, strict) if patterns else None


def _rm_active_expansion(word, raw_known=True):
    if not raw_known:
        return "$" in word or "`" in word
    i, quote = 0, None
    while i < len(word):
        ch = word[i]
        if quote == "'":
            if ch == "'":
                quote = None
        elif ch == "\\":
            i += 2
            continue
        elif ch == "'" and quote is None:
            quote = "'"
        elif ch == '"':
            quote = None if quote == '"' else '"'
        elif ch == "`":
            return True
        elif ch == "$" and i + 1 < len(word) and (word[i + 1].isalnum() or word[i + 1] in "_{(@*#?$!-"):
            return True
        i += 1
    return False


def _rm_opaque_words(tokens, raw):
    single, multi, operands = 0, 0, False
    for token, word in zip(tokens[1:], (raw or tokens)[1:]):
        if word == "--" and not operands:
            operands = True
            continue
        if not _rm_active_expansion(word, raw is not None):
            continue
        spread = ("$@" in word or "$*" in word or "[@]" in word or "[*]" in word)
        if raw is not None and word.startswith('"') and word.endswith('"') and len(word) > 1 and not spread:
            single += 0 if operands else 1
        else:
            multi += 1
    return single, multi


def _rm_dynamic_flags_rule(tokens, cwd, raw, cwd_known):
    single, multi = _rm_opaque_words(tokens, raw)
    if multi:
        return "rm-recursive-unparsed-target"
    if not single:
        return None
    known = raw is not None
    literal = [t for t, w in zip(tokens[1:], (raw or tokens)[1:]) if not _rm_active_expansion(w, known)
               and not t.startswith("-")]
    after = list((raw or tokens)[1:])
    operands_after_dd = after[after.index("--") + 1:] if "--" in after else []
    if single > 1 or any(_rm_active_expansion(w, known) for w in operands_after_dd):
        return "rm-recursive-unparsed-target"
    if not literal:
        return None
    return _rm_rule(["rm", "-rf", "--", *literal], cwd, cwd_known, ["rm", "-rf", "--", *literal], True)


def _rm_rule(tokens, cwd, cwd_known=True, raw=None, wrapped=False, embedded=False):
    if not _rm_recursive_force(tokens):
        try:
            return _rm_dynamic_flags_rule(tokens, cwd, raw, cwd_known)
        except Exception:
            return "rm-recursive-unparsed-target"
    try:
        raw = list(tokens) if raw is None and all(_rm_safe_word(t) or t.startswith("-") for t in tokens[1:]) else raw
        if raw is None or len(raw) != len(tokens):
            return "rm-recursive-unparsed-target"
        pairs = _rm_target_pairs(tokens, raw)
        if wrapped and (not pairs or "{}" in [w for _, w in pairs]):
            return "rm-recursive-unparsed-target"
        if not pairs:
            return None
        literal = [] if embedded else [t for t, w in pairs if RM_QUOTED_LITERAL.fullmatch(w)]
        rule = _rm_literal_rule(literal, cwd)
        if rule:
            return rule
        targets = [w for t, w in pairs if embedded or not RM_QUOTED_LITERAL.fullmatch(w)]
        if not targets:
            return None
        if not all(_rm_safe_word(t) for t in targets):
            return "rm-recursive-unparsed-target"
        return _rm_budgeted(targets, cwd, cwd_known)
    except Exception:
        return "rm-recursive-unparsed-target"


def _rm_budgeted(targets, cwd, cwd_known):
    import threading
    import time
    deadline = _RM_STATE["deadline"] or time.monotonic() + RM_GLOB_BUDGET_S
    anchors = _RM_STATE["anchors"]
    outcome = {}

    def work():
        _RM_STATE["anchors"] = anchors
        try:
            outcome["rule"] = _rm_analyse(targets, cwd, cwd_known)
        except Exception:
            outcome["rule"] = "rm-recursive-unparsed-target"

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(max(0.0, deadline - time.monotonic()))
    if worker.is_alive() or "rule" not in outcome:
        return "rm-recursive-glob-budget-exceeded"
    return outcome["rule"]


def _rm_word(word, raw):
    raw = word if raw is None else raw
    name = Path(word.lstrip("({!")).name.lower()
    plain = name in ("rm", "srm")
    if not plain and set(name) & set(RM_GLOB_CHARS) and fnmatch.fnmatchcase("rm", name):
        return "quoted"
    if plain and not set(raw) & set("'\"\\$`"):
        return "rm"
    bare = re.sub(r"['\"\\\\$`]", "", raw)
    return "quoted" if plain or Path(bare.lstrip("({!")).name.lower() in ("rm", "srm") else None


def _rm_recursive_force(tokens):
    for t in tokens[1:]:
        if t == "--":
            break
        if t.startswith("--"):
            word = t[2:].split("=", 1)[0]
            if word and "recursive".startswith(word):
                return True
        elif t.startswith("-") and len(t) > 1 and ("r" in t[1:] or "R" in t[1:]):
            return True
    return False


def _rm_in_segment(tokens, raw, start, skip=()):
    for k in range(start, len(tokens)):
        if k in skip:
            continue
        kind = _rm_word(tokens[k], raw[k] if raw is not None else None)
        if kind:
            return k, kind
    return None, None


def _rm_command_index(segment, raw):
    i = 0
    while i < len(segment):
        word = raw[i] if raw is not None else segment[i]
        if RM_REDIRECT_FD.fullmatch(word) or RM_REDIRECT_ATTACHED.fullmatch(word):
            i += 1
        elif RM_REDIRECT_OP.fullmatch(word):
            i += 2
        elif re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", segment[i], re.S):
            i += 1
        else:
            break
    return i + _executable_index(segment[i:])


DELETERS = frozenset(("rm", "unlink", "shred", "rmdir", "srm"))
FIND_NAMES = frozenset(("find", "gfind", "fd", "fdfind"))
FIND_ONE_VALUE = frozenset((
    "-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex", "-iregex", "-lname", "-ilname",
    "-newer", "-anewer", "-cnewer", "-perm", "-type", "-xtype", "-user", "-group", "-uid", "-gid", "-size", "-mtime",
    "-atime", "-ctime", "-mmin", "-amin", "-cmin", "-Bmin", "-Btime", "-Bnewer", "-links", "-inum", "-samefile",
    "-maxdepth", "-mindepth", "-fstype", "-context", "-printf", "-fprint", "-fprint0", "-fls", "-used", "-flags",
    "-regextype", "-files0-from", "-D", "-f"))
FIND_EXEC = frozenset(("-exec", "-execdir", "-ok", "-okdir"))
FD_EXEC = frozenset(("-x", "--exec", "-X", "--exec-batch"))


def _deletes(tokens, depth=0):
    if depth > RM_NESTED_LIMIT:
        return False
    i = _rm_command_index(tokens, None)
    if i >= len(tokens):
        return False
    tokens = tokens[i:]
    name = _prog(tokens[0])
    if name in DELETERS:
        return True
    if name == "git" or (name.startswith("git-") and name[4:] in GIT_COMMANDS):
        return _git_rule(tokens if name == "git" else ["git", name[4:], *tokens[1:]]) is not None
    if name in FIND_NAMES:
        return _find_rule(tokens, depth + 1) is not None
    inline = _inline_code(tokens)
    if inline is None:
        return False
    kind, code = inline
    if kind == "program":
        return _inline_delete(code)
    return any(_deletes(s, depth + 1) for s in _segments(_shell_normalize(code)))


def _find_rule(tokens, depth=0):
    args = tokens[1:]
    if _prog(tokens[0]) in {"fd", "fdfind"}:
        for i, a in enumerate(args):
            if a in FD_EXEC and _deletes(args[i + 1:], depth + 1):
                return "find-exec-delete"
            if a.startswith(("--exec=", "--exec-batch=")) and _deletes([a.split("=", 1)[1], *args[i + 1:]], depth + 1):
                return "find-exec-delete"
        return None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-delete":
            return "find-delete"
        if a in FIND_EXEC:
            j = i + 1
            while j < len(args) and args[j] not in {";", "+"}:
                j += 1
            if _deletes(args[i + 1:j], depth + 1):
                return "find-exec-delete"
            i = j + 1
            continue
        if a == "-fprintf":
            i += 3
            continue
        if a in FIND_ONE_VALUE or re.fullmatch(r"-newer[aBcmt][aBcmt]", a):
            i += 2
            continue
        if a == "-depth" and i + 1 < len(args) and re.fullmatch(r"[-+]?\d+", args[i + 1]):
            i += 2
            continue
        i += 1
    return None


def _find_values(tokens):
    if _prog(tokens[0]) not in {"find", "gfind"}:
        return set()
    values, i = set(), 1
    while i < len(tokens):
        a = tokens[i]
        if a in FIND_EXEC:
            j = i + 1
            while j < len(tokens) and tokens[j] not in {";", "+"}:
                j += 1
            i = j + 1
            continue
        if a == "-fprintf":
            values.update(range(i + 1, min(i + 3, len(tokens))))
            i += 3
            continue
        if a in FIND_ONE_VALUE or re.fullmatch(r"-newer[aBcmt][aBcmt]", a):
            values.add(i + 1)
            i += 2
            continue
        if a == "-depth" and i + 1 < len(tokens) and re.fullmatch(r"[-+]?\d+", tokens[i + 1]):
            values.add(i + 1)
            i += 2
            continue
        i += 1
    return values


INTERPRETERS = re.compile(r"^(?:python[0-9.]*|pypy[0-9.]*|ipython[0-9.]*|node|nodejs|deno|bun|perl[0-9.]*|ruby[0-9.]*|php[0-9.]*"
                          r"|lua[0-9.]*|luajit|rscript|r|tclsh[0-9.]*|wish[0-9.]*|expect|julia|irb|swift)$")
NODE_VALUE_OPTIONS = frozenset(("-r", "--require", "--import", "--loader", "--experimental-loader", "--input-type",
                                "--stack-size", "--conditions", "-C", "--title", "--env-file", "--max-old-space-size",
                                "--disable-warning", "--redirect-warnings", "--unhandled-rejections",
                                "--dns-result-order"))
OPTIONS_WITH_VALUE = {"python": {"-W", "-X"}, "pypy": {"-W", "-X"}, "node": NODE_VALUE_OPTIONS,
                      "nodejs": NODE_VALUE_OPTIONS, "bun": NODE_VALUE_OPTIONS, "ruby": {"-I", "-r"}, "perl": {"-I"},
                      "php": {"-d", "-c", "-z", "-t"}, "lua": {"-l"}, "luajit": {"-l", "-j"}}
INLINE_DELETE_NAMES = (
    r"(?:\bshutil\s*\.\s*rmtree|\bos\s*\.\s*(?:remove|unlink|rmdir|removedirs)"
    r"|\.\s*(?:unlink|rmdir|rmSync|rmdirSync|unlinkSync|rm_rf|rm_r|rm)"
    r"|\bfs(?:\s*\.\s*promises)?\s*\.\s*(?:rm|rmdir|unlink)|\bFileUtils\s*\.\s*(?:rm|rm_f|remove_dir|remove_entry(?:_secure)?|remove_file|safe_unlink)"
    r"|\bFile\s*\.\s*(?:delete|unlink)|\bDir\s*\.\s*delete|\bDeno\s*\.\s*remove(?:Sync)?|\brimraf(?:\s*\.\s*sync)?"
    r"|\brmtree|\bunlink|\brmdir|\bremove_tree|\brm|\bfile\s*\.\s*remove|\.\s*removeItem(?:AtPath|AtURL)?(?:Error)?)")
INLINE_DELETE = re.compile(
    INLINE_DELETE_NAMES + r"\s*[(\'\"$@<]"
    r"|\b(?:unlink|rmdir)\s+(?:for|foreach|glob|map|grep|sort|keys|values|readdir)\b|\b(?:unlink|rmdir)\s*(?:[;}]|$)"
    r"|\bfile\s+delete\b|\.\s*(?:rmtree|rm_rf|rm_r|unlink|rmdir)[ \t]*(?=$|[;\n}])"
    r"|\bPathname\s*(?:\.\s*new\s*)?\([^()\n]*\)\s*\.\s*(?:delete|unlink|rmtree|rmdir)\b"
    r"|\b(?:FileUtils\s*\.\s*(?:rm_rf|rm_r|rm_f|rm|remove_dir|remove_entry(?:_secure)?|remove_file|rmdir|rmtree|safe_unlink)"
    r"|File\s*\.\s*(?:delete|unlink)|Dir\s*\.\s*(?:delete|unlink|rmdir))[ \t]+(?=[\w\"'\[%:@$(])"
    r"|(?:&\s*(?=(?:File|FileUtils|Dir|Pathname)\s*\.\s*method\s*\()|(?=(?:File|FileUtils|Dir|Pathname)\s*\.\s*method"
    r"\s*\([^)]*\)\s*(?:\.\s*(?:call|to_proc)\b|\.\s*\(|\[)))\b(?:File|FileUtils|Dir|Pathname)\s*\.\s*method\s*\(\s*:"
    r"(?:delete|unlink|rm_rf|rm_r|rm_f|rm|remove_dir|remove_entry\w*|remove_file|rmdir|rmtree)\s*\)"
    r"|\b(?:map|starmap|imap(?:_unordered)?|map_async|filter|forEach|each|apply|apply_async|submit|then|for_each)\s*\("
    r"[^;\n]*?" + INLINE_DELETE_NAMES + r"\s*[,)]", re.M)
INLINE_DELETE_CALL = re.compile(INLINE_DELETE_NAMES + r"\s*\(")
PY_DELETE_IMPORT = re.compile(r"\bfrom\s+(?:shutil|os|pathlib|os\.path)\s+import\s+\(?([^;\n)]*)")
JS_DELETE_BIND = re.compile(r"\{([^{}]*)\}\s*=\s*(?:await\s+)?(?:require|import)\s*\(\s*['\"](?:node:)?fs(?:/promises)?['\"]\s*\)"
                            r"(?:\s*\.\s*promises)?|\bimport\s*\{([^{}]*)\}\s*from\s*['\"](?:node:)?fs(?:/promises)?['\"]")
PY_DELETE_WORDS = frozenset(("rmtree", "remove", "unlink", "rmdir", "removedirs"))
JS_DELETE_WORDS = frozenset(("rm", "rmSync", "rmdir", "rmdirSync", "unlink", "unlinkSync"))
DELETE_ALIAS = re.compile(r"(\$?[A-Za-z_]\w*)\s*=\s*((?:[A-Za-z_$][\w$]*\s*\.\s*)+[A-Za-z_]\w*)\s*(?=[;\n,)]|$)")
PHP_DELETE_NAME = re.compile(r"""(\$\w+)\s*=\s*['"](?:unlink|rmdir)['"]""")
RUBY_INCLUDE = re.compile(r"\binclude\s+FileUtils\b")
RUBY_BARE_DELETE = re.compile(r"(?<![\w.:])(?:rm_rf|rm_r|rm_f|rm|remove_dir|remove_entry(?:_secure)?|remove_file|rmdir|rmtree"
                              r"|safe_unlink)(?:\s*\(|[ \t]+(?=[\w\"'\[%:@$]))")
LITERAL_GETATTR = re.compile(r"""\bgetattr\s*\(\s*([A-Za-z_][\w.]*)\s*,\s*['"](\w+)['"]\s*\)""")
LITERAL_SUBSCRIPT = re.compile(r"""([\w)\]])(?:\.\s*__dict__\s*)?\[\s*['"]([A-Za-z_]\w*)['"]\s*\]""")
INLINE_DELETE_CALLBACK = re.compile(
    r"\b(?:array_map|array_walk|array_filter|call_user_func(?:_array)?|register_shutdown_function)\s*\(\s*"
    r"""['"]\s*(?:unlink|rmdir)\s*['"]""")
PROCESS_CALL = re.compile(r"\b(?:system|popen|Popen|run|call|check_call|check_output|exec|execSync|execFileSync|spawn"
                          r"|shell_exec|passthru|proc_open|pcntl_exec|doShellScript|execute|system2|execFile"
                          r"|capture2e?|capture3|popen[23]e?|pipeline(?:_[rw]+)?"
                          r"|spawnSync|getoutput|getstatusoutput|exec[lv]\w*|spawn[lv]\w*|posix_spawnp?)\s*\(|`"
                          r"|\b(?:system|exec|spawn)\s+(?=[\"'])|\bdo\s+shell\s+script\s+(?=[\"'])"
                          r"""|\|\s*(?:getline\b|["'](?:/bin/)?(?:ba|z|da|k)?sh["'])""")
INLINE_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"' + r"|'((?:[^'\\]|\\.)*)'|`([^`]*)`")


def _inline_code(tokens):
    found = _inline_code_one(tokens)
    family = re.sub(r"[0-9.]+$", "", _prog(tokens[0]))
    if found is None or found[0] != "program" or family not in {"ruby", "perl"}:
        return found
    codes, i = [], 1
    while i < len(tokens):
        token = tokens[i]
        if token == "--" or (not token.startswith("-") and codes):
            break
        if token in {"-e", "-E"} and i + 1 < len(tokens):
            codes.append(tokens[i + 1])
            i += 2
            continue
        i += 2 if token in OPTIONS_WITH_VALUE.get(family, ()) else 1
    return ("program", "\n".join(codes)) if len(codes) > 1 else found


def _inline_code_one(tokens):
    executable = _prog(tokens[0])
    if executable in SHELLS:
        i = 1
        while i < len(tokens):
            token = tokens[i]
            if token == "--" or not token.startswith(("-", "+")):
                return None
            if token in {"-o", "+o", "-O", "+O"}:
                i += 2
                continue
            if not token.startswith("--") and "c" in token[1:]:
                j = i + 1
                if j < len(tokens) and tokens[j] == "--":
                    j += 1
                return ("shell", tokens[j]) if j < len(tokens) else None
            i += 1
        return None
    if INTERPRETERS.match(executable):
        family = re.sub(r"[0-9.]+$", "", executable)
        php = family == "php"
        i = 1
        while i < len(tokens):
            token = tokens[i]
            if php and token in {"-r", "--run", "-B", "--process-begin", "-R", "--process-code", "-E", "--process-end"}:
                return ("program", tokens[i + 1]) if i + 1 < len(tokens) else None
            if not php and (token in {"--eval", "--print"} or token.startswith(("--eval=", "--print="))):
                if "=" in token:
                    return ("program", token.split("=", 1)[1])
                return ("program", tokens[i + 1]) if i + 1 < len(tokens) else None
            if family == "deno" and token == "eval":
                j = i + 1
                while j < len(tokens) and tokens[j].startswith("-") and tokens[j] != "--":
                    j += 1
                j += j < len(tokens) and tokens[j] == "--"
                return ("program", tokens[j]) if j < len(tokens) else None
            if not token.startswith("-") or token in {"-m", "--"}:
                return None
            if not php and not token.startswith("--") and len(token) > 1:
                step, code = _interpreter_cluster(family, token)
                if step == "code":
                    if code:
                        return ("program", code)
                    return ("program", tokens[i + 1]) if i + 1 < len(tokens) else None
                if step == "module":
                    return None
                i += 2 if step == "value-next" else 1
                continue
            i += 2 if token in OPTIONS_WITH_VALUE.get(family, ()) else 1
        return None
    if executable in AWKS:
        i = 1
        while i < len(tokens):
            token = tokens[i]
            if token in {"-e", "--source"} or token.startswith("--source="):
                if "=" in token:
                    return ("program", token.split("=", 1)[1])
                return ("program", tokens[i + 1]) if i + 1 < len(tokens) else None
            if token in {"-f", "--file"} or token.startswith("--file="):
                return None
            if token == "--":
                return ("program", tokens[i + 1]) if i + 1 < len(tokens) else None
            if token in {"-F", "-v"}:
                i += 2
                continue
            if token.startswith("-") and len(token) > 1:
                i += 1
                continue
            return ("program", token)
        return None
    if executable == "osascript":
        codes, i = [], 1
        while i < len(tokens):
            if tokens[i] == "-e" and i + 1 < len(tokens):
                codes.append(tokens[i + 1])
                i += 2
            elif tokens[i] in {"-l", "-s"}:
                i += 2
            else:
                i += 1
        return ("program", "\n".join(codes)) if codes else None
    return None


AWKS = frozenset(("awk", "gawk", "mawk", "nawk"))


INTERPRETER_EVAL = {"python": "c", "pypy": "c", "ipython": "c", "node": "ep", "nodejs": "ep", "deno": "ep",
                    "bun": "ep", "perl": "eE", "ruby": "e", "lua": "e", "luajit": "e", "rscript": "e", "r": "e",
                    "expect": "c", "julia": "eE", "swift": "e"}
INTERPRETER_VALUE = {"python": "WXQ", "pypy": "WXQ", "node": "rC", "nodejs": "rC", "deno": "r", "bun": "r",
                     "perl": "MmIxiCdD", "ruby": "IrCEFKxWT", "lua": "l", "luajit": "lj"}
EVAL_NEXT_FAMILIES = frozenset(("node", "nodejs", "deno", "bun", "julia"))
INTERPRETER_DIGITS = {"perl": "l0", "ruby": "0"}


def _interpreter_cluster(family, token):
    letters = token[1:]
    k = 0
    while k < len(letters):
        ch = letters[k]
        if ch in INTERPRETER_EVAL.get(family, ""):
            rest = letters[k + 1:]
            if family in EVAL_NEXT_FAMILIES and set(rest) <= set(INTERPRETER_EVAL[family]):
                return "code", ""
            return "code", rest
        if family in {"python", "pypy"} and ch == "m":
            return "module", ""
        if ch in INTERPRETER_DIGITS.get(family, ""):
            k += 1
            digits = "01234567"
            if ch == "0" and letters[k:k + 1] in ("x", "X"):
                k, digits = k + 1, "0123456789abcdefABCDEF"
            while k < len(letters) and letters[k] in digits:
                k += 1
            continue
        if ch in INTERPRETER_VALUE.get(family, ""):
            return ("value-next" if k == len(letters) - 1 else "flag"), ""
        k += 1
    return "flag", ""


FOLD_PAIR = re.compile(r'"((?:[^"\\]|\\.)*)"\s*(?:[+.]\s*)?"((?:[^"\\]|\\.)*)"'
                       r"|'((?:[^'\\]|\\.)*)'\s*(?:[+.]\s*)?'((?:[^'\\]|\\.)*)'"
                       r'|"((?:[^"\\]|\\.)*)"\s*(?:[+.]\s*)?\'((?:[^\'\\]|\\.)*)\''
                       r"|'((?:[^'\\]|\\.)*)'\s*(?:[+.]\s*)?\"((?:[^\"\\]|\\.)*)\"")
FOLD_PAREN = re.compile(r'(?<![\w\])])\(\s*("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')\s*\)')


def _fold_literals(code):
    for _ in range(64):
        folded = FOLD_PAREN.sub(lambda m: m.group(1), code, count=1)
        if folded == code:
            folded = FOLD_PAIR.sub(lambda m: '"' + "".join(g for g in m.groups() if g is not None) + '"', code,
                                   count=1)
        if folded == code:
            return code
        code = folded
    return code


ARGV_TOKEN = re.compile(r'(?P<s>"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')|(?P<open>[\[({])|(?P<close>[\])}])'
                        r'|(?P<comma>,)|(?P<kw>[A-Za-z_]\w*\s*=(?!=)|[A-Za-z_]\w*:(?!:))|(?P<atom>[^\s,\[\](){}"\']+)')
ARGV_SPAN = 4000
DENO_COMMAND = re.compile(r"""\bCommand\s*\(\s*(['"])([^'"]+)\1\s*,\s*\{[^{}]*?\bargs\s*:\s*\[([^\]]*)\]""")
QUOTE_EXEC = re.compile(r"(?:\bqx|%x)\s*([({\[<|/!'\"])")
QUOTE_PAIRS = {"(": ")", "{": "}", "[": "]", "<": ">"}
RUBY_WORDS = re.compile(r"%[wWiI]\s*([({\[<|/!])")


def _quote_exec_bodies(code):
    out = []
    for m in QUOTE_EXEC.finditer(code):
        close = QUOTE_PAIRS.get(m.group(1), m.group(1))
        end = code.find(close, m.end())
        if end > 0:
            out.append(code[m.end():end])
    return out


def _ruby_word_lists(code):
    for _ in range(16):
        m = RUBY_WORDS.search(code)
        if not m:
            return code
        close = QUOTE_PAIRS.get(m.group(1), m.group(1))
        end = code.find(close, m.end())
        if end < 0:
            return code
        words = code[m.end():end].split()
        code = code[:m.start()] + "[" + ", ".join(repr(w) for w in words) + "]" + code[end + 1:]
    return code


def _program_argv_commands(code):
    import shlex as _shlex
    out = []
    for match in PROCESS_CALL.finditer(code):
        if match.group(0) == "`":
            continue
        start = match.end()
        closing = match.group(0).endswith("(")
        words, element, depth, brace, paren, commas, skip_kw = [], [], 1, 0, 0, 0, False

        def flush():
            if element:
                words.append(_shlex.quote(element[0]) if len(element) == 1 and element[0] is not None
                             else '"$_ae_arg"')
                element.clear()
        for token in ARGV_TOKEN.finditer(code, start, min(len(code), start + ARGV_SPAN)):
            kind, text = token.lastgroup, token.group()
            if kind == "open":
                depth += 1
                if text == "{":
                    brace += 1
                elif text == "(":
                    paren += 1
                    if not brace:
                        element.append(None)
                else:
                    flush()
                continue
            if kind == "close":
                depth -= 1
                if depth == 0:
                    break
                if text == "}":
                    brace = max(0, brace - 1)
                elif text == ")":
                    paren = max(0, paren - 1)
                else:
                    flush()
                continue
            if brace or paren:
                continue
            if not closing and depth == 1 and kind == "atom" and (
                    text.startswith(";") or text in {"or", "and", "if", "unless"}):
                break
            if kind == "comma":
                flush()
                commas += 1
                skip_kw = False
                continue
            if kind == "kw":
                skip_kw = True
                continue
            if not skip_kw:
                element.append(text[1:-1] if kind == "s" else None)
        flush()
        name = match.group(0).rstrip("( ")
        if words and words[0].startswith('"$') and name.startswith("spawn"):
            words = words[1:]
        if len(words) >= 2 and words[0] == words[1] and re.match(r"(?:exec|spawn|posix_spawn)", name):
            words = words[1:]
        if commas and len(words) >= 2 and not words[0].startswith('"$'):
            out.append(" ".join(words))
    for m in DENO_COMMAND.finditer(code):
        args = re.findall(r"'([^']*)'|\"([^\"]*)\"", m.group(3))
        out.append(_shlex.quote(m.group(2)) + "".join(" " + _shlex.quote(a or b) for a, b in args))
    return out


def _blank_literals(code):
    return INLINE_STRING.sub(lambda m: m.group(0)[0] + " " * (len(m.group(0)) - 2) + m.group(0)[-1], code)


def _bound_names(code):
    names = []
    for m in PY_DELETE_IMPORT.finditer(code):
        for part in m.group(1).split(","):
            words = part.split()
            if words and words[0] in PY_DELETE_WORDS:
                names.append(words[-1] if len(words) == 3 and words[1] == "as" else words[0])
    for m in JS_DELETE_BIND.finditer(code):
        for part in (m.group(1) or m.group(2)).split(","):
            words = re.split(r"\s*:\s*|\s+as\s+", part.strip())
            if words and words[0] in JS_DELETE_WORDS:
                names.append(words[-1])
    for m in DELETE_ALIAS.finditer(code):
        if re.search("(?:" + INLINE_DELETE_NAMES + r")$", m.group(2)):
            names.append(m.group(1))
    names += [m.group(1) for m in PHP_DELETE_NAME.finditer(code)]
    return [n for n in names if re.fullmatch(r"\$?[A-Za-z_]\w*", n)]


def _bound_delete(code, blank):
    if RUBY_INCLUDE.search(blank) and RUBY_BARE_DELETE.search(blank):
        return True
    for name in _bound_names(code):
        word = r"(?<![\w.$])" + re.escape(name) + r"(?![\w$])"
        if re.search(word + r"\s*\(", blank) or re.search(
                r"\b(?:map|starmap|imap(?:_unordered)?|map_async|filter|forEach|each|apply|apply_async|submit|then"
                r"|for_each)\s*\(\s*(?:[^(),]*,\s*)*" + word + r"\s*[,)]", blank):
            return True
    return False


def _literal_attributes(code):
    for _ in range(8):
        folded = LITERAL_SUBSCRIPT.sub(r"\1.\2", LITERAL_GETATTR.sub(r"\1.\2", code))
        if folded == code:
            return code
        code = folded
    return code


CODE_MODULES = ("os", "shutil", "subprocess", "pathlib", "fs", "child_process", "FileUtils", "File", "Dir")
CODE_IMPORT_AS = re.compile(r"\bimport\s+(os|shutil|subprocess|pathlib)\s+as\s+([A-Za-z_]\w*)")
CODE_MODULE_ALIAS = re.compile(r"(?<![\w.$])(?:(?:const|let|var|local)\s+)?([A-Za-z_$][\w$]*)\s*=\s*(?:"
                               r"(" + "|".join(CODE_MODULES) + r")|require\s*\(\s*['\"](?:node:)?(fs|child_process)"
                               r"(?:/promises)?['\"]\s*\))\s*(?=[;\n,]|$)")
CODE_DUNDER_IMPORT = re.compile(r"""\b__import__\s*\(\s*(['"])(\w+)\1\s*\)""")
CODE_VARS = re.compile(r"\bvars\s*\(\s*([A-Za-z_]\w*)\s*\)")
CODE_WRAPPED_CALLEE = re.compile(r"(?<![\w)\]$])\(\s*((?:[A-Za-z_$][\w$]*\s*\.\s*)*[A-Za-z_$][\w$]*)\s*\)(?=\s*\()")
CODE_FROM_IMPORT = re.compile(r"\bfrom\s+([\w.]+)\s+import\s*\(([^)]*)\)")
CODE_RUBY_SCOPE = re.compile(r"(?<=[A-Za-z0-9_\]])::(?=[A-Za-z_])")
CODE_SEND = re.compile(r"\.\s*(?:public_send|__send__|send)\s*\(\s*:(\w+)\s*(?:,\s*)?")
CODE_CALL_APPLY = re.compile(r"\.\s*(?:call|apply)\s*\(\s*(?:null|undefined|this|[A-Za-z_$][\w$]*)\s*(?:,\s*|(?=\)))")
CODE_TUPLE_ARGV = re.compile(r"\b(?:run|call|check_call|check_output|Popen|getoutput|spawn\w*|exec\w*|posix_spawnp?)"
                             r"\s*\(\s*(\()")


CODE_EVALUATES = re.compile(r"\b(?:exec|eval|compile|execfile|runpy|Function|instance_eval|class_eval|module_eval"
                            r"|load|loadstring|dostring|include_string|evalfile|run_path|run_module|interp)\s*[(\s]")


PERL_QUOTE = re.compile(r"\bqq?\s*(?:\(([^()]*)\)|\{([^{}]*)\}|\[([^\[\]]*)\]|<([^<>]*)>)")


def _normalize_code(code):
    code = code.replace("\\\n", "")
    code = PERL_QUOTE.sub(lambda m: '"' + next(g for g in m.groups() if g is not None).replace('"', '\\"') + '"', code)
    code = CODE_DUNDER_IMPORT.sub(lambda m: m.group(2), code)
    code = CODE_VARS.sub(lambda m: m.group(1) + ".__dict__", code)
    code = CODE_FROM_IMPORT.sub(lambda m: "from %s import %s" % (m.group(1), " ".join(m.group(2).split()).strip(", ")),
                                code)
    code = CODE_RUBY_SCOPE.sub(".", code)
    code = CODE_SEND.sub(lambda m: "." + m.group(1) + "(", code)
    code = CODE_CALL_APPLY.sub("(", code)
    for _ in range(8):
        folded = CODE_WRAPPED_CALLEE.sub(lambda m: m.group(1), code)
        if folded == code:
            break
        code = folded
    pairs = [(m.group(2), m.group(1)) for m in CODE_IMPORT_AS.finditer(code)]
    pairs += [(m.group(1), m.group(2) or m.group(3)) for m in CODE_MODULE_ALIAS.finditer(code)]
    for alias, module in pairs:
        if alias != module and alias not in CODE_MODULES:
            code = re.sub(r"(?<![\w.$])" + re.escape(alias) + r"(?=\s*\.)", module, code)
    for _ in range(8):
        m = CODE_TUPLE_ARGV.search(code)
        if not m:
            break
        j = _matching_paren(code, m.start(1) + 1)
        if j is None:
            break
        code = code[:m.start(1)] + "[" + code[m.start(1) + 1:j] + "]" + code[j + 1:]
    return code


def _inline_delete(code):
    if "\\n" in code and _inline_delete(code.replace("\\n", "\n")):
        return True
    code = _literal_attributes(_normalize_code(code))
    blank = _blank_literals(code)
    if INLINE_DELETE.search(blank) or INLINE_DELETE_CALLBACK.search(code) or _bound_delete(code, blank):
        return True
    if not CODE_EVALUATES.search(blank) and not PROCESS_CALL.search(blank):
        return False
    for match in INLINE_STRING.finditer(code):
        literal = next(group for group in match.groups() if group is not None)
        if INLINE_DELETE_CALL.search(literal):
            return True
    return False


PERL_WORDS = re.compile(r"\bqw\s*([({\[<|/!])")
R_VECTOR = re.compile(r"""\bc\s*\(\s*((?:"[^"\\]*"|'[^'\\]*')(?:\s*,\s*(?:"[^"\\]*"|'[^'\\]*'))*)\s*\)""")
TCL_EXEC = re.compile(r"(?:^|[\[;{\n])\s*(?:exec|spawn)\s+(?:-(?:ignorestderr|keepnewline|noecho|nottycopy|nottyinit|"
                      r"console|pty|ignore\s+\S+|open\s+\S+|leaveopen\s+\S+)\s+)*(?:--\s+)?([^\]\n;}]+)")
PERL_SHELL_PIPE = re.compile(r"""\bopen\s*\(?[^;]*?(?:['"]\|-['"]\s*,\s*['"](?:/bin/)?(?:ba|z|da|k)?sh['"]"""
                             r"""|['"]\|\s*(?:/bin/)?(?:ba|z|da|k)?sh\s*['"])""")
PERL_PRINT = re.compile(r"""\bprintf?\s*\(?\s*(?:\$\w+|\{\s*\$\w+\s*\}|[A-Z]\w*)\s+("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
AWK_PIPE = re.compile(r"""\bprintf?\s*\(?\s*("(?:[^"\\]|\\.)*")[^|\n]*\|\s*"(?:/bin/)?(?:ba|z|da|k)?sh\"""")
PIPE_OPEN = re.compile(r"^\s*\|\s*(.+)$|^(.+?)\s*\|\s*$", re.S)
CALL_LITERAL = re.compile(r"""\s*(?:[rbfuRBFU]{1,2})?("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`]*`)""")


def _perl_word_lists(code):
    for _ in range(16):
        m = PERL_WORDS.search(code)
        if not m:
            return code
        close = QUOTE_PAIRS.get(m.group(1), m.group(1))
        end = code.find(close, m.end())
        if end < 0:
            return code
        words = code[m.end():end].split()
        code = code[:m.start()] + "(" + ", ".join('"%s"' % w.replace('"', '\\"') for w in words) + ")" + code[end + 1:]
    return code


def _call_commands(code):
    out = []
    for match in PROCESS_CALL.finditer(code):
        if match.group(0) == "`":
            continue
        literal = CALL_LITERAL.match(code, match.end())
        if literal:
            out.append(literal.group(1)[1:-1])
    for match in INLINE_STRING.finditer(code):
        literal = next(group for group in match.groups() if group is not None)
        pipe = PIPE_OPEN.fullmatch(literal)
        if pipe and "|" not in literal.strip().strip("|"):
            out.append(pipe.group(1) or pipe.group(2))
    out.extend(m.group(1)[1:-1] for m in AWK_PIPE.finditer(code))
    out.extend(m.group(1).strip() for m in TCL_EXEC.finditer(code))
    if PERL_SHELL_PIPE.search(code):
        out.extend(m.group(1)[1:-1].replace("\\n", "\n") for m in PERL_PRINT.finditer(code))
    return out


def _shell_deletes(text):
    try:
        segments = _segments(_shell_normalize(text))
    except (ValueError, IndexError):
        return False
    return any(_deletes(segment) for segment in segments)


def _backtick_is_text(name):
    return re.sub(r"[0-9.]+$", "", name) in {"python", "pypy"}


def _program_rule(code, cwd, depth, cwd_known=True, backtick_runs=True):
    code = _normalize_code(code)
    if _inline_delete(code):
        return "interpreter-inline-delete"
    for body in _quote_exec_bodies(code):
        nested = destructive_rule(body, cwd, depth + 1, cwd_known)
        if nested:
            return nested
    code = R_VECTOR.sub(lambda m: "[" + m.group(1) + "]", _perl_word_lists(_ruby_word_lists(code)))
    commands = _call_commands(code)
    for command in commands:
        nested = destructive_rule(command, cwd, depth + 1, cwd_known)
        if nested:
            return nested
    if any(_shell_deletes(command) for command in commands):
        return "interpreter-inline-delete"
    if not PROCESS_CALL.search(code if backtick_runs else code.replace("`", " ")) and not DENO_COMMAND.search(code):
        return None
    folded = _fold_literals(code)
    for text in (code, folded) if folded != code else (code,):
        for match in INLINE_STRING.finditer(text):
            literal = next(group for group in match.groups() if group is not None)
            nested = destructive_rule(literal, cwd, depth + 1, cwd_known)
            if nested:
                return nested
        for command in _program_argv_commands(text):
            if _deletes(_split_words(command)):
                return "interpreter-inline-delete"
            nested = destructive_rule(command, cwd, depth + 1, cwd_known)
            if nested:
                return nested
        if text is folded and any(_shell_deletes(command) for command in _call_commands(text)):
            return "interpreter-inline-delete"
    return None


RM_ANY_WORD = re.compile(r"(?i)(?:^|[\s;&|(`'\"/=])rm(?=[\s;&|)`'\"]|$)")
RM_NESTED_LIMIT = 4
RM_TEXT_LIMIT = 100_000
RM_HINT = re.compile(r"(?i)rm|\$|`")
RM_DATA_COMMANDS = {"cat", "echo", "grep", "head", "less", "more", "printf", "rg", "tail", "sed"}
RM_WORD_LIMIT = 20_000
RM_WORD = re.compile(r"[;&|<>()]+|[^\s;&|<>()]+")
RM_HEREDOC_DATA = frozenset(("cat", "tee", "grep", "rg", "head", "tail", "less", "more", "wc", "sort", "uniq", "cut",
                             "tr", "git", "diff", "cmp", "od", "xxd", "hexdump", "base64", "md5", "md5sum", "shasum",
                             "sha1sum", "sha256sum", "jq", "yq", "column", "fold", "fmt", "nl", "tac", "rev", "printf",
                             "echo", "paste", "comm", "join", "strings", "file", "gzip", "bzip2", "xz", "zstd",
                             "pbcopy", "xclip", "mail", "true", ":"))
RM_HEREDOC_MARK = "__hd8f_{}__"
GIT_DATA_OPTIONS = frozenset(("-m", "--message", "--grep", "--format", "--pretty", "--author", "--committer",
                              "--date", "--trailer", "<<<"))


def _rm_looks_recursive_force(text):
    text = text.replace(",", " ").replace(":", " ").replace("\\0", " ").replace("\\x00", " ").replace("\\n", " ")
    text = text.replace("\0", " ").replace("\\t", " ")
    if not RM_ANY_WORD.search(text):
        return False
    words = text.replace("'", " ").replace('"', " ").split()
    flags = "".join(w.lstrip("-") for w in words if w.startswith("-") and not w.startswith("--"))
    return "r" in flags.lower() or any(w.startswith("--r") and "recursive".startswith(w[2:]) for w in words)


def _rm_string_candidates(token):
    candidates = [token]
    if "=" in token:
        candidates.append(token.split("=", 1)[1])
    if re.match(r"-[A-Za-z]\S", token):
        candidates.append(token[2:])
    return [c for c in candidates if re.search(r"[\s;&|]", c)]


REDIRECT_TOKEN = re.compile(r"(?:\d+|\{\w+\})?(?:<<-?|<>|<&|>&|>>|>\||&>>|&>|<|>)(.*)", re.S)


def _without_redirects(tokens):
    out, skip = tokens[:1], False
    for token in tokens[1:]:
        if skip:
            skip = False
            continue
        match = REDIRECT_TOKEN.fullmatch(token)
        if match and not HERESTRING.fullmatch(token):
            skip = not match.group(1)
            continue
        out.append(token)
    return out


def _rm_reads_stdin(tokens):
    tokens = _without_redirects(tokens)
    if _prog(tokens[0]) not in SHELLS or _inline_code(tokens) is not None:
        return False
    rest = [t for t in tokens[1:] if not t.startswith(("-", "+"))]
    return not rest or "-s" in tokens[1:] or _is_stdin_file(rest[0])


def _rm_stdin_shell(segments):
    for segment in segments:
        i = _rm_command_index(segment, None)
        if i >= len(segment):
            continue
        if _rm_reads_stdin(segment[i:]):
            return True
        if _prog(segment[i]) in SHELLS and any(_prog(t) == "xargs" for t in segment[:i]):
            return True
    return False


SHELL_WORD_START = " \t\n;&|()<>"


def _shell_normalize(command):
    out, i, n, quote = [], 0, len(command), None
    while i < n:
        ch = command[i]
        if quote == "'":
            out.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == "$'":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(command[i + 1])
                i += 2
                continue
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            if command[i + 1] == "\n":
                i += 2
                continue
            out.append(command[i:i + 2])
            i += 2
            continue
        if quote == '"':
            out.append(ch)
            if ch == '"':
                quote = None
            i += 1
            continue
        if ch == "'":
            quote = "$'" if i and command[i - 1] == "$" else "'"
        elif ch == '"':
            quote = '"'
        elif ch == "#" and (i == 0 or command[i - 1] in SHELL_WORD_START):
            end = command.find("\n", i)
            i = n if end < 0 else end
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _rm_substitutions(command):
    out, i, n, quote = [], 0, len(command), None
    while i < n:
        ch = command[i]
        if quote == "'":
            if ch == "'":
                quote = None
        elif ch == "\\":
            i += 2
            continue
        elif ch == "'" and quote is None:
            quote = "'"
        elif ch == '"':
            quote = None if quote == '"' else '"'
        elif ch == "`":
            end = command.find("`", i + 1)
            if end < 0:
                break
            out.append(command[i + 1:end])
            i = end
        elif (command.startswith("$(", i) and not command.startswith("$((", i)) or (
                quote is None and command[i:i + 2] in ("<(", ">(", "=(")
                and (command[i] != "=" or i == 0 or command[i - 1] in SHELL_WORD_START)):
            depth, j = 1, i + 2
            if re.search(r"(?:^|[\s;&|(])case\s", command[i + 2:]):
                end = _matching_paren(command, i + 2)
                depth, j = (0, end + 1) if end is not None else (1, n)
            while j < n and depth:
                if command[j] == "(":
                    depth += 1
                elif command[j] == ")":
                    depth -= 1
                j += 1
            if depth:
                break
            out.append(command[i + 2:j - 1])
            i = j - 1
        i += 1
    return out


def _rm_heredocs(command):
    n = len(command)
    i, q, arith, stack = 0, None, 0, []
    pending, docs, spans, cuts = [], [], [], []
    while i < n:
        ch = command[i]
        if q == "'":
            if ch == "'":
                q = None
            i += 1
            continue
        if ch == "\\":
            i += 2
            continue
        if ch == "'" and q is None:
            q = "'"
            i += 1
            continue
        if ch == '"':
            q = None if q == '"' else '"'
            i += 1
            continue
        if command.startswith("$(", i) and not command.startswith("$((", i):
            if q == '"':
                stack.append(0)
                q = None
            elif stack:
                stack[-1] += 1
            i += 2
            continue
        if q == '"':
            i += 1
            continue
        if stack and ch in "()":
            if ch == "(":
                stack[-1] += 1
            elif stack[-1]:
                stack[-1] -= 1
            else:
                stack.pop()
                q = '"'
            i += 1
            continue
        if command.startswith("$((", i) or command.startswith("((", i):
            arith += 1
            i += 3 if command.startswith("$((", i) else 2
            continue
        if arith and command.startswith("))", i):
            arith -= 1
            i += 2
            continue
        if ch == "#" and not arith and (i == 0 or command[i - 1] in SHELL_WORD_START):
            end = command.find("\n", i)
            i = n if end < 0 else end
            continue
        if ch == "\n":
            if pending:
                j = i + 1
                for delim, quoted, dash in pending:
                    lines, closed = [], False
                    while j < n:
                        end = command.find("\n", j)
                        end = n if end < 0 else end
                        line = command[j:end]
                        j = end + 1
                        if dash:
                            line = line.lstrip("\t")
                        if line == delim:
                            closed = True
                            break
                        lines.append(line)
                    if not closed:
                        return command, []
                    docs.append((quoted, "\n".join(lines)))
                cuts.append((i + 1, min(j, n), ""))
                pending = []
                i = min(j, n)
                continue
            i += 1
            continue
        if (not arith and command.startswith("<<", i) and not command.startswith("<<<", i)
                and (i == 0 or command[i - 1] != "<")):
            j = i + 2
            dash = j < n and command[j] == "-"
            j += dash
            while j < n and command[j] in " \t":
                j += 1
            k, word, quoted = j, [], False
            while k < n and command[k] not in " \t\r\n;&|<>()":
                c = command[k]
                if c == "\\":
                    quoted = True
                    word.append(command[k + 1:k + 2])
                    k += 2
                elif c in "'\"":
                    quoted = True
                    close = command.find(c, k + 1)
                    if close < 0:
                        return command, []
                    word.append(command[k + 1:close])
                    k = close + 1
                else:
                    word.append(c)
                    k += 1
            delim = "".join(word)
            if not delim or "$" in delim or "`" in delim:
                return command, []
            pending.append((delim, quoted, dash))
            cuts.append((i, k, "<< " + RM_HEREDOC_MARK.format(len(spans))))
            spans.append(delim)
            i = k
            continue
        i += 1
    if not spans:
        return command, []
    docs.extend((quoted, "") for _, quoted, _ in pending)
    out, pos = [], 0
    for start, end, text in cuts:
        out.append(command[pos:start])
        out.append(text)
        pos = end
    out.append(command[pos:])
    return "".join(out), docs


def _rm_consumer(segment):
    head = re.sub(r"^(?:[A-Za-z_][A-Za-z0-9_]*=)?\$\(", "", segment[0]) if segment else ""
    words = [*head.lstrip("(").split(), *segment[1:]] if head else segment[1:]
    while words and words[0] in ("(", "{", "!"):
        words = words[1:]
    i = _rm_command_index(words, None)
    return words[i:], any(_prog(t) == "xargs" for t in words[:i])


def _rm_heredoc_rule(quoted, body, segment, opaque, stdin_shell, cwd, depth):
    if not body.strip():
        return None
    tokens, via_xargs = _rm_consumer(segment)
    name = _prog(tokens[0]) if tokens else ""
    if tokens and ((INTERPRETERS.match(name) and _inline_code(tokens) is None)
                   or _code_consumer(tokens) == "program"):
        return _program_rule(body, cwd, depth, False, not (quoted and _backtick_is_text(name)))
    if tokens and _code_consumer(tokens) == "pwsh":
        return _pwsh_rule(body, cwd, depth)
    if not tokens or stdin_shell or via_xargs or name not in RM_HEREDOC_DATA:
        return destructive_rule(body, cwd, depth + 1, False)
    if opaque and _rm_looks_recursive_force(body):
        return "rm-recursive-unparsed-target"
    if not quoted:
        for sub in _rm_substitutions(body):
            rule = destructive_rule(sub, cwd, depth + 1, False)
            if rule:
                return rule
    return None


def _rm_heredoc_is_data(segment, opaque, stdin_shell):
    tokens, via_xargs = _rm_consumer(segment)
    name = _prog(tokens[0]) if tokens else ""
    if not tokens or opaque or stdin_shell or via_xargs or name not in RM_HEREDOC_DATA:
        return False
    return True


def _rm_opaque_command_word(segments, raw_segments):
    aligned = len(raw_segments) == len(segments)
    for index, segment in enumerate(segments):
        raw = raw_segments[index] if aligned and len(raw_segments[index]) == len(segment) else None
        words, _ = _rm_consumer(raw if raw is not None else segment)
        if words and ("$" in words[0] or "`" in words[0]):
            return True
    return False


def _rm_git_data(tokens):
    data = set()
    for k, token in enumerate(tokens):
        cluster = re.match(r"-([A-Za-z]*?)m(.*)$", token, re.S) if not token.startswith("--") else None
        if (token in GIT_DATA_OPTIONS or (cluster and not cluster.group(2))) and k + 1 < len(tokens):
            data.add(k + 1)
        elif cluster and cluster.group(2) or token.startswith(tuple(o + "=" for o in GIT_DATA_OPTIONS
                                                                      if o.startswith("--"))):
            data.add(k)
    return data


DATA_OPTIONS = frozenset(("-m", "--message", "--body", "--title", "--description", "--notes", "--comment",
                          "--subject", "--summary", "--text", "--msg", "--note"))


PROGRAM_DATA_OPTIONS = {
    "curl": frozenset(("-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--data-ascii", "--json",
                       "-F", "--form", "--form-string", "-H", "--header", "-A", "--user-agent", "-e", "--referer",
                       "-b", "--cookie", "-u", "--user", "--url-query")),
    "wget": frozenset(("--post-data", "--body-data", "--header", "-U", "--user-agent", "--referer"))}


def _option_data(tokens, data_consumer):
    out = set()
    own = PROGRAM_DATA_OPTIONS.get(_prog(tokens[0]), frozenset())
    for k, token in enumerate(tokens[1:], 1):
        if token in own and k + 1 < len(tokens):
            out.add(k + 1)
        elif token.startswith("--") and token.split("=", 1)[0] in own and "=" in token:
            out.add(k)
        elif token in DATA_OPTIONS and k + 1 < len(tokens):
            out.add(k + 1)
        elif token.startswith("--") and token.split("=", 1)[0] in DATA_OPTIONS and "=" in token:
            out.add(k)
        elif data_consumer and token == "<<<" and k + 1 < len(tokens):
            out.add(k + 1)
        elif data_consumer and token.startswith("<<<"):
            out.add(k)
    return out


def _rm_bind_positional(code, tokens):
    import shlex as _shlex
    try:
        position = tokens.index(code, 1)
    except ValueError:
        return code
    args = tokens[position + 1:]
    if not args:
        return code
    quoted = [_shlex.quote(a) for a in args]
    rest = " ".join(quoted[1:])
    out = code.replace('"$@"', rest).replace('"$*"', _shlex.quote(" ".join(args[1:])))
    split = [" ".join(_shlex.quote(w) for w in a.split()) for a in args]
    out = out.replace("$@", " ".join(split[1:])).replace("$*", " ".join(split[1:]))
    out = re.sub(r'"\$\{?(\d)\}?"|\$\{(\d)\}|\$(\d)',
                 lambda m: ((quoted if m.group(1) else split)[int(next(g for g in m.groups() if g))]
                            if int(next(g for g in m.groups() if g)) < len(quoted) else m.group(0)), out)
    if re.search(r"\$\{?[\d@*#]|\bshift\b", out) and _rm_looks_recursive_force(" ".join(args) + " " + code):
        return None
    return out


def _rm_over_budget():
    import time
    return _RM_STATE["deadline"] is not None and time.monotonic() > _RM_STATE["deadline"]


def _rm_frame_context(command):
    frames = _RM_STATE["frames"]
    parts = []
    for k, (_, visible) in enumerate(frames):
        child = frames[k + 1][0] if k + 1 < len(frames) else command
        if child not in visible:
            child = child.replace('"', '\\"')
        parts.append(visible.replace(child, "", 1))
    parts.append(command)
    return "\n".join(parts)


def _rm_scan_strings(command, segments, cwd, depth):
    stdin_shell = _rm_stdin_shell(segments)
    raw_segments = _segments(command, posix=False)
    pieces = []
    for index, segment in enumerate(segments):
        head = segment[_rm_command_index(segment, None)] if _rm_command_index(segment, None) < len(segment) else ""
        name = _prog(head) if head else ""
        tokens = segment[_rm_command_index(segment, None):]
        if (name in RM_DATA_COMMANDS and not stdin_shell) or (
                tokens and (_inline_code(tokens) or ("",))[0] == "program"):
            continue
        raw = raw_segments[index] if index < len(raw_segments) else segment
        limit = len(segment)
        inline = _inline_code(tokens) if tokens else None
        if inline is not None and inline[0] == "shell" and not stdin_shell and inline[1] in tokens[1:]:
            limit = len(segment) - len(tokens) + tokens.index(inline[1], 1) + 1
            raw = raw[:limit] if len(raw) == len(segment) else raw
        offset = len(segment) - len(tokens)
        data = ({offset + k for k in _rm_git_data(tokens)} if name == "git" and not stdin_shell
                else {offset + k for k in _option_data(tokens, name in RM_HEREDOC_DATA)}
                if not stdin_shell and tokens and not _tail_head(name) else set())
        if inline is not None and inline[0] == "shell" and inline[1] in tokens[1:]:
            data = data | {offset + tokens.index(inline[1], 1)}
        if name == "eval":
            data = data | set(range(offset + 1, len(segment)))
        if data and len(raw) != len(segment):
            text = " ".join(shlex.quote(w) for k, w in enumerate(segment[:limit]) if k not in data)
        else:
            text = " ".join(w for k, w in enumerate(raw) if k not in data)
        pieces.extend(m.group(m.lastindex) for m in INLINE_STRING.finditer(text) if m.lastindex)
        for k, token in enumerate(segment[1:limit], 1):
            if _rm_over_budget():
                return _budget_rule()
            if k not in data:
                pieces.extend(_rm_string_candidates(token))
    seen = set()
    for piece in pieces:
        if piece in seen or piece == command or not RM_HINT.search(piece):
            continue
        seen.add(piece)
        if _rm_over_budget():
            return _budget_rule()
        rule = destructive_rule(piece, cwd, depth + 1, True)
        if rule and rule.startswith("rm-"):
            return rule
    return None


STDIN_PRODUCERS = frozenset(("echo", "printf", "print"))
COMPOUND_OPEN = frozenset(("while", "until", "for", "select", "if", "case", "{"))
COMPOUND_CLOSE = frozenset(("done", "fi", "esac", "}"))
HERESTRING = re.compile(r"(\d*|\{\w+\})<<<(.*)", re.S)
HEREDOC_MARK = re.compile(r"__hd8f_(\d+)__")


def _pipelines(command):
    try:
        tokens = _shell_tokens(command, True)
    except ValueError:
        return []
    pipes, pipe, current, depth = [], [], [], 0
    for token in tokens:
        if token and set(token) <= {";", "&", "|", "\n"}:
            if token == "|" and current and re.fullmatch(r"\d*>>?", current[-1]):
                current[-1] += "|"
                continue
            if current:
                pipe.append(current)
                current = []
            if token not in {"|", "|&"} and depth <= 0:
                if pipe:
                    pipes.append(pipe)
                pipe, depth = [], 0
            continue
        if not current and pipe and token in COMPOUND_OPEN:
            depth += 1
        elif not current and token in COMPOUND_OPEN and depth:
            depth += 1
        elif not current and token in COMPOUND_CLOSE and depth:
            depth -= 1
        current.append(token)
    if current:
        pipe.append(current)
    if pipe:
        pipes.append(pipe)
    return [[s for s in (_unwrap_segment(x) for x in p) if s] for p in pipes]


def _herestring_split(tokens):
    rest, words, take = [], [], False
    for token in tokens:
        if take:
            words.append(token)
            take = False
            continue
        match = HERESTRING.fullmatch(token)
        if match:
            if match.group(2):
                words.append(match.group(2))
            else:
                take = True
            continue
        rest.append(token)
    return rest, words


def _interp_reads_stdin(tokens):
    family = re.sub(r"[0-9.]+$", "", _prog(tokens[0]))
    positional, i = [], 1
    while i < len(tokens):
        token = tokens[i]
        if token == "--":
            positional.extend(tokens[i + 1:])
            break
        if token == "-" or not token.startswith("-"):
            positional.append(token)
            i += 1
            continue
        if token in OPTIONS_WITH_VALUE.get(family, ()):
            i += 2
            continue
        if not token.startswith("--") and family in INTERPRETER_VALUE:
            step, _ = _interpreter_cluster(family, token)
            if step == "module":
                return False
            i += 2 if step == "value-next" else 1
            continue
        i += 1
    if not positional or _is_stdin_file(positional[0]):
        return True
    return family in {"deno", "bun"} and positional[:2] == ["run", "-"]


def _code_consumer(tokens):
    tokens = _without_redirects(tokens)
    name = _prog(tokens[0])
    if name in {"source", "."}:
        return "shell" if len(tokens) == 1 or _is_stdin_file(tokens[1]) else None
    if name in PWSH_NAMES:
        return "pwsh" if _pwsh_reads_stdin(tokens) else None
    if name in SHELLS:
        return "shell" if _rm_reads_stdin(tokens) else None
    if INTERPRETERS.match(name):
        return "program" if _inline_code(tokens) is None and _interp_reads_stdin(tokens) else None
    if name in AWKS:
        for k, token in enumerate(tokens[1:], 1):
            value = (tokens[k + 1] if token in {"-f", "--file"} and k + 1 < len(tokens)
                     else token.split("=", 1)[1] if token.startswith("--file=")
                     else token[2:] if token.startswith("-f") and len(token) > 2 else None)
            if value is not None:
                return "program" if _is_stdin_file(value) else None
        return None
    if name == "osascript":
        if "-e" in tokens[1:]:
            return None
        rest, k = [], 1
        while k < len(tokens):
            if tokens[k] in {"-l", "-s"}:
                k += 2
                continue
            if tokens[k] == "-" or not tokens[k].startswith("-"):
                rest.append(tokens[k])
            k += 1
        return "program" if not rest or _is_stdin_file(rest[0]) else None
    return None


def _echo_payload(tokens):
    name, args = _prog(tokens[0]), list(tokens[1:])
    if name in {"echo", "print"}:
        while args and re.fullmatch(r"-[neEsrRlz]+", args[0]):
            args = args[1:]
        if not args:
            return None
        return _ansi_c_body(" ".join(args))
    if args[:1] == ["--"]:
        args = args[1:]
    if not args:
        return None
    return _printf_out(args)


def _split_words(text):
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _exec_fd_payloads(command, heredocs):
    pool = []
    for pipe in _pipelines(command):
        for segment in pipe:
            if segment and _prog(segment[0]) == "exec":
                pool += _herestring_split(segment)[1]
                pool += [heredocs[int(m.group(1))][1] for token in segment for m in HEREDOC_MARK.finditer(token)
                         if int(m.group(1)) < len(heredocs)]
    return pool


def _stdin_rule(command, heredocs, cwd, depth):
    pool = _exec_fd_payloads(command, heredocs)
    for pipe in _pipelines(command):
        payloads, fed_by_find = [], False
        for segment in pipe:
            rest, here = _herestring_split(segment)
            own = here + [heredocs[int(m.group(1))][1] for token in segment for m in HEREDOC_MARK.finditer(token)
                          if int(m.group(1)) < len(heredocs)]
            literal = [False] * len(here) + [heredocs[int(m.group(1))][0] for token in segment
                                             for m in HEREDOC_MARK.finditer(token) if int(m.group(1)) < len(heredocs)]
            i = _rm_command_index(rest, None)
            x = next((n for n, w in enumerate(rest[:i + 1]) if _prog(w) in ("xargs", "parallel")), None)
            if x is not None:
                j = x + 1
                while j < len(rest) and rest[j].startswith("-") and rest[j] != "--":
                    j += 2 if rest[j] in WRAPPER_VALUE_OPTIONS["xargs"] else 1
                j += j < len(rest) and rest[j] == "--"
                pre, tokens = rest[:j], (rest[j:] or ["echo"])
            elif i >= len(rest):
                payloads += own
                continue
            else:
                pre, tokens = rest[:i], rest[i:]
            name = _prog(tokens[0])
            fed = payloads + own
            if fed_by_find and _deletes(rest if x is None else tokens):
                return "find-exec-delete"
            if x is not None:
                null, replace = _xargs_options(pre)
                if replace is not None:
                    for text in fed:
                        for line in text.split("\0" if null else "\n"):
                            if line.strip():
                                rule = destructive_rule(_git_join([w.replace(replace, line) for w in tokens]), cwd,
                                                        depth + 1, False)
                                if rule:
                                    return rule
                words = [w for text in fed for w in (text.split("\0") if null else _split_words(text)) if w]
                if words:
                    rule = destructive_rule(_git_join(tokens + words), cwd, depth + 1, False)
                    if rule:
                        return rule
                elif name == "git" or name.startswith("git-"):
                    filled = [w.replace(replace, ".") for w in tokens] if replace is not None else tokens + ["."]
                    rule = destructive_rule(_git_join(filled), cwd, depth + 1, False)
                    if rule:
                        return rule
            else:
                consumer = _code_consumer(tokens)
                quoted_at = [False] * len(payloads) + literal + [False] * len(pool)
                for text, quoted in zip(fed + pool, quoted_at) if consumer else ():
                    rule = (destructive_rule(text, cwd, depth + 1, False) if consumer == "shell"
                            else _pwsh_rule(text, cwd, depth) if consumer == "pwsh"
                            else _program_rule(text, cwd, depth, False, not (quoted and _backtick_is_text(name))))
                    if rule:
                        return rule
            if name in FIND_NAMES or _lists_files(tokens):
                fed_by_find = True
            if name in STDIN_PRODUCERS:
                text = _echo_payload(tokens)
                if text:
                    payloads.append(text)
            payloads += own
    return None


GH_QUIET_FORMS = {"pr": ("list", "view"), "issue": ("list", "view")}
GH_QUIET_DATA = r"[A-Za-z0-9][A-Za-z0-9._/@:-]*"
GH_QUIET_TEXT = r"[^`$\\;&|<>(){}\n]*"
GH_QUIET_JQ = r"\.(?:\[[0-9]*\]|\.?[A-Za-z_][A-Za-z0-9_]*)*"
GH_QUIET_OPTIONS = {"-R": GH_QUIET_DATA, "--repo": GH_QUIET_DATA, "-s": r"[a-z]+", "--state": r"[a-z]+",
                    "-L": r"[0-9]+", "--limit": r"[0-9]+", "-S": GH_QUIET_TEXT, "--search": GH_QUIET_TEXT,
                    "-A": GH_QUIET_DATA, "--author": GH_QUIET_DATA, "-B": GH_QUIET_DATA, "--base": GH_QUIET_DATA,
                    "--json": r"(?:number|url)(?:,(?:number|url))*", "-q": GH_QUIET_JQ, "--jq": GH_QUIET_JQ}


def _quiet_command_word(words):
    if len(words) < 3 or _prog(words[0]) != "gh" or words[2] not in GH_QUIET_FORMS.get(words[1], ()):
        return False
    rest, k, seen = words[3:], 0, set()
    while k < len(rest):
        word = rest[k]
        name, eq, value = word.partition("=") if word.startswith("--") else (word, "", "")
        if name in GH_QUIET_OPTIONS:
            seen.add(name)
            if not eq:
                k += 1
                if k >= len(rest):
                    return False
                value = rest[k]
            if not re.fullmatch(GH_QUIET_OPTIONS[name], value):
                return False
        elif word.startswith("-") or not re.fullmatch(GH_QUIET_DATA, word):
            return False
        k += 1
    return not seen & {"-q", "--jq"} or "--json" in seen


def _command_word_args(tokens, raw_tokens):
    if raw_tokens is None or len(raw_tokens) != len(tokens):
        return tokens
    text = " ".join(raw_tokens)
    m = re.match(r'("?)(\$\(|`)', text)
    if not m:
        return tokens
    start = m.end()
    if m.group(2) == "`":
        end = text.find("`", start)
        if end < 0:
            return tokens
        after = end + 1
    else:
        end = _matching_paren(text, start)
        if end is None:
            if m.group(1) or ")" in text[start:]:
                return tokens
            end = len(text)
        after = end + 1
    if m.group(1):
        if text[after:after + 1] != '"':
            return tokens
        after += 1
    if after < len(text) and text[after] != " ":
        return tokens
    body = text[start:end]
    if re.search(r"[`;&|<>\n\\]|\$\(", body):
        return tokens
    try:
        segments = _segments(body)
    except (ValueError, IndexError, RecursionError):
        return tokens
    if len(segments) != 1 or not segments[0]:
        return tokens
    words = segments[0]
    i = 0
    while i < len(words) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[i], re.S):
        i += 1
    if (i >= len(words) or _executable_index(words) != i
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", words[i]) or not _quiet_command_word(words[i:])):
        return tokens
    edge, n = -1, 0
    while n < len(raw_tokens) and edge < min(after, len(text)):
        edge += 1 + len(raw_tokens[n])
        n += 1
    if edge != min(after, len(text)):
        return tokens
    return tokens[:1] + tokens[n:]


def _segment_rule(tokens, raw_tokens, cwd, first, wrapped, depth, cwd_known, stdin_shell, assigns, original):
    executable = _prog(tokens[0])
    if SANDBOX_PROBE["on"] and executable == "sandbox-exec":
        return SANDBOX_PROBE_HIT
    if set(executable) & set(RM_GLOB_CHARS) and fnmatch.fnmatchcase("git", executable):
        executable = "git"
    word_raw = raw_tokens[0] if raw_tokens is not None else tokens[0]
    if ("$" in word_raw or "`" in word_raw) and (
            _rm_recursive_force(_command_word_args(tokens, raw_tokens))
            or _rm_looks_recursive_force(" ".join(tokens) + " " + assigns)
            or (depth and _rm_looks_recursive_force(_rm_frame_context(original)))):
        return "rm-recursive-unparsed-target"
    if "$" in word_raw or "`" in word_raw:
        for k, piece in enumerate(tokens[:4]):
            dashed = re.search(r"(?:^|[/)`])git-([a-z][a-z0-9-]*)$", piece, re.I)
            if dashed and dashed.group(1).lower() in GIT_COMMANDS:
                rule = _git_rule(["git", dashed.group(1).lower(), *tokens[k + 1:]])
                if rule:
                    return rule
        for k in range(1, min(len(tokens), 4)):
            rule = _git_rule(["git", *tokens[k:]])
            if rule:
                return rule
    for code in _code_args(tokens):
        rule = destructive_rule(code, cwd, depth + 1, False)
        if rule:
            return rule
    if executable in PWSH_NAMES:
        for code in _code_args(tokens):
            rule = _pwsh_rule(code, cwd, depth)
            if rule:
                return rule
    inline = _inline_code(tokens)
    if inline is not None:
        kind, code = inline
        if kind == "shell":
            code = _rm_bind_positional(code, tokens)
            if code is None:
                return "rm-recursive-unparsed-target"
        return (destructive_rule(code, cwd, depth + 1, False) if kind == "shell"
                else _program_rule(code, cwd, depth, False))
    if executable in DISPLAY_COMMANDS and not stdin_shell:
        return None
    if executable == "eval":
        return destructive_rule(" ".join(tokens[1:]), cwd, depth + 1, False)
    rule = None
    word = _rm_word(tokens[0], raw_tokens[0] if raw_tokens is not None else None)
    if word == "rm":
        rule = _rm_rule(tokens, cwd, first, raw_tokens, wrapped)
    elif word == "quoted":
        rule = "rm-recursive-unparsed-target" if _rm_recursive_force(tokens) else None
    elif executable == "git":
        rule = _git_rule(_strip_redirects(tokens), cwd if cwd_known else "")
    elif executable.startswith("git-") and executable[4:] in GIT_COMMANDS:
        rule = _git_rule(["git", executable[4:], *_strip_redirects(tokens[1:])], cwd if cwd_known else "")
    elif executable in FIND_NAMES:
        rule = _find_rule(tokens)
    if rule is None and word is None and executable != "git":
        k, inner = _rm_in_segment(tokens, raw_tokens, 0, _find_values(tokens))
        if inner == "quoted":
            rule = "rm-recursive-unparsed-target" if _rm_recursive_force(tokens[k:]) else None
        elif k is not None:
            rule = _rm_rule(tokens[k:], cwd, False, raw_tokens[k:] if raw_tokens is not None else None,
                            True, k > 0)
    if rule or word or executable == "git" or executable in FIND_NAMES or executable in TAIL_DATA:
        return rule
    for k in range(1, len(tokens)):
        if _tail_head(_prog(tokens[k])):
            return destructive_rule(_git_join(tokens[k:]), cwd, depth + 1, False)
    return None


def _strip_redirects(tokens):
    out, skip = [], False
    for token in tokens:
        if skip:
            skip = False
        elif RM_REDIRECT_FD.fullmatch(token) or RM_REDIRECT_ATTACHED.fullmatch(token):
            continue
        elif RM_REDIRECT_OP.fullmatch(token):
            skip = True
        else:
            out.append(token)
    return out


TAIL_DATA = frozenset(("man", "info", "help", "which", "type", "whereis", "whatis", "apropos", "tldr", "history",
                       "alias", "unalias", "complete", "compgen", "hash", "test", "[", "[[", "declare", "typeset",
                       "readonly", "local", "export", "unset", "read", "getopts", "printenv"))
TAIL_HEADS = frozenset(("git", "eval", "trap", "watch", "parallel", "source", ".", "su", "runuser", "osascript",
                        "xargs"))


def _tail_head(name):
    return (name in TAIL_HEADS or name in FIND_NAMES or name in SHELLS or name in AWKS
            or bool(INTERPRETERS.match(name)) or (name.startswith("git-") and name[4:] in GIT_COMMANDS))


WATCH_VALUE = frozenset(("-n", "--interval", "-q", "--equexit"))
CODE_OPTION_PROGRAMS = frozenset(("su", "runuser", "script", "flock", "sg", "login", "nsenter", "chroot"))


def _code_args(tokens):
    name, args = _prog(tokens[0]), list(tokens[1:])
    if name == "trap":
        while args and args[0].startswith("-") and args[0] != "-":
            stop = args[0] == "--"
            args = args[1:]
            if stop:
                break
        return [args[0]] if len(args) >= 2 and args[0] not in ("", "-") else []
    if name == "watch":
        i = 0
        while i < len(args) and args[i].startswith("-") and len(args[i]) > 1:
            i += 2 if args[i] in WATCH_VALUE else 1
        return [" ".join(args[i:])] if args[i:] else []
    if name in CODE_OPTION_PROGRAMS:
        out = []
        for k, a in enumerate(args):
            if a in {"-c", "--command"} and k + 1 < len(args):
                out.append(args[k + 1])
            elif a.startswith("--command="):
                out.append(a.split("=", 1)[1])
        return out
    if name in SHELL_LIKE:
        for k, a in enumerate(args):
            if _shell_like_code_option(name, a) and k + 1 < len(args):
                return [" ".join(args[k + 1:]) if name != "nu" else args[k + 1]]
        return []
    if name in {"nix-shell", "nix"}:
        return [args[k + 1] for k, a in enumerate(args[:-1]) if a in {"--run", "--command"}]
    if name in {"sqlite3", "sqlite"}:
        return [m.group(1) for a in args for m in re.finditer(r"(?m)^\s*\.(?:system|shell)\s+(.+)$", a)]
    if name in VIM_NAMES:
        values = [args[k + 1] for k, a in enumerate(args[:-1]) if a in {"-c", "--cmd"}]
        values += [a[1:] for a in args if a.startswith("+") and len(a) > 1]
        return [m.group(1) for v in values for m in [VIM_BANG.match(v)] if m]
    if name == "lldb":
        values = [args[k + 1] for k, a in enumerate(args[:-1]) if a in {"-o", "--one-line", "-O", "--one-line-before-file",
                                                                       "-k", "--one-line-on-crash"}]
        return [v.split(None, 2)[2] for v in values if re.match(r"\s*platform\s+shell\s+\S", v)]
    if name == "tmux":
        i = 0
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in {"-L", "-S", "-f", "-c", "-T"} else 1
        if i >= len(args) or args[i] not in TMUX_RUN:
            return []
        rest, j = [], i + 1
        while j < len(args):
            if args[j] == "--":
                rest = args[j + 1:]
                break
            if args[j].startswith("-") and len(args[j]) > 1:
                j += 2 if args[j][-1] in "stcenxyFlfwhLSTXYp" and len(args[j]) == 2 else 1
                continue
            rest = args[j:]
            break
        return [" ".join(rest)] if rest else []
    if name == "parallel":
        marks = [k for k, a in enumerate(args) if a in {":::", "::::", ":::+", "::::+"}]
        cut = marks[0] if marks else len(args)
        template = [a for a in args[:cut] if not a.startswith("-")]
        values = [a for a in args[cut:] if a not in {":::", "::::", ":::+", "::::+"}]
        out = list(values) + ([" ".join(template)] if template else [])
        if template:
            out += [" ".join(template).replace("{}", v) if "{}" in " ".join(template) else " ".join(template) + " " + v
                    for v in values]
        return out
    return []


SHELL_LIKE = frozenset(("pwsh", "pwsh-preview", "powershell", "nu"))
PWSH_NAMES = frozenset(("pwsh", "pwsh-preview", "powershell"))
PWSH_DELETE = re.compile(r"(?i)(?:^|[;|{(\s&])(?:Remove-Item|ri|del|erase|rd|rmdir|rm)(?=\s|\(|$|[;|}])"
                         r"|\[\s*(?:System\s*\.\s*)?IO\s*\.\s*(?:File|Directory)\s*\]\s*::\s*Delete\s*\("
                         r"|\.\s*Delete\s*\(")
PWSH_EXPRESSION = re.compile(r"""(?i)(?:^|[;|{(\s&])(?:Invoke-Expression|iex)\s+(?:-Command\s+)?("(?:[^"`]|`.)*"|'[^']*')""")
PWSH_START = re.compile(r"""(?i)(?:^|[;|{(\s&])(?:Start-Process|saps|start)\s+(?:-FilePath\s+)?(['"]?)([\w./-]+)\1"""
                        r"""((?:\s+-(?!ArgumentList\b)\w+(?:\s+(?!-)\S+)?)*)\s+-ArgumentList\s+"""
                        r"""((?:'[^']*'|"[^"]*"|[^\s,'"-][^\s,]*)(?:\s*,\s*(?:'[^']*'|"[^"]*"|[^\s,'"-][^\s,]*))*)""")


def _shell_like_code_option(name, option):
    option = option.lower()
    if option in SHELL_LIKE_CODE:
        return True
    return name in PWSH_NAMES and len(option) >= 3 and "-command".startswith(option)


def _pwsh_rule(code, cwd, depth):
    rule = destructive_rule(code, cwd, depth + 1, False)
    if rule:
        return rule
    if PWSH_DELETE.search(code):
        return "interpreter-inline-delete"
    for m in PWSH_EXPRESSION.finditer(code):
        rule = destructive_rule(m.group(1)[1:-1], cwd, depth + 1, False)
        if rule:
            return rule
    for m in PWSH_START.finditer(code):
        args = [a.strip("'\"") for a in re.findall(r"'[^']*'|\"[^\"]*\"|[^\s,]+", m.group(4))]
        rule = destructive_rule(" ".join(shlex.quote(w) for w in [m.group(2), *args]), cwd, depth + 1, False)
        if rule:
            return rule
    return None


def _pwsh_reads_stdin(tokens):
    args = [a.lower() for a in tokens[1:]]
    for k, a in enumerate(args):
        if _shell_like_code_option(_prog(tokens[0]), a) or a in {"-file", "-f"}:
            return k + 1 < len(args) and args[k + 1] == "-"
    return not any(not a.startswith("-") for a in args)
SHELL_LIKE_CODE = frozenset(("-c", "-command", "--command", "--commands", "-commandwithargs", "-cwa"))
VIM_NAMES = frozenset(("vim", "vi", "nvim", "view", "ex", "gvim", "mvim", "rvim", "vimdiff", "nvi", "elvis"))
VIM_BANG = re.compile(r"\s*:?\s*(?:silent!?\s+)?(?:exe(?:cute)?\s+['\"])?!(.+?)['\"]?\s*$")
TMUX_RUN = frozenset(("new", "new-session", "neww", "new-window", "splitw", "split-window", "run", "run-shell",
                      "respawnp", "respawn-pane", "respawnw", "respawn-window", "popup", "display-popup"))
EXEC_ENV = frozenset(("GIT_EDITOR", "EDITOR", "VISUAL", "GIT_SEQUENCE_EDITOR", "GIT_PAGER", "PAGER", "GIT_SSH_COMMAND",
                      "GIT_SSH", "GIT_ASKPASS", "SSH_ASKPASS", "GIT_EXTERNAL_DIFF", "MANPAGER", "LESSOPEN",
                      "GIT_PROXY_COMMAND", "BROWSER", "PROMPT_COMMAND", "BASH_ENV", "ENV"))
ASSIGN = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.S)


def _env_code(segment, i):
    out = []
    head = _prog(segment[i]) if i < len(segment) else ""
    scope = list(segment[:i]) + (list(segment[i + 1:]) if head in {"export", "declare", "typeset", "local", "readonly",
                                                                    "env"} else [])
    for token in scope:
        m = ASSIGN.fullmatch(token)
        if m and m.group(1) in EXEC_ENV and m.group(2).strip():
            out.append(m.group(2))
    for k, token in enumerate(segment[:i + 1]):
        if _prog(token) != "env":
            continue
        j = k + 1
        while j < len(segment):
            a = segment[j]
            if a in {"-S", "--split-string"} and j + 1 < len(segment):
                out.append(" ".join([segment[j + 1], _git_join(segment[j + 2:])]))
                break
            if a.startswith("--split-string="):
                out.append(" ".join([a.split("=", 1)[1], _git_join(segment[j + 1:])]))
                break
            if re.fullmatch(r"-[iv0]*S.+", a):
                out.append(" ".join([a[a.index("S") + 1:], _git_join(segment[j + 1:])]))
                break
            if not a.startswith("-") and not ASSIGN.fullmatch(a):
                break
            j += 1
    return out


def _cd_target(tokens, base):
    if _prog(tokens[0]) not in {"cd", "pushd", "chdir"}:
        return None
    args = [a for a in tokens[1:] if not re.fullmatch(r"-[LPe@]+", a)]
    if args[:1] == ["--"]:
        args = args[1:]
    if not args:
        return str(Path.home())
    target = args[0]
    if target == "-" or any(ch in target for ch in "$`*?[{") or len(args) > 1:
        return None
    target = os.path.expanduser(target)
    return os.path.normpath(target if os.path.isabs(target) else os.path.join(base, target))


LISTERS = frozenset(("ls", "gls", "exa", "eza", "lsd", "tree", "fd", "fdfind", "find", "gfind", "locate", "mdfind"))


def _lists_files(tokens):
    name = _prog(tokens[0])
    if name in LISTERS or (name in {"rg", "ripgrep"} and "--files" in tokens[1:]):
        return True
    if name == "git":
        sub, _, _ = _git_split(tokens)
        return sub in {"ls-files", "ls-tree", "ls-remote", "diff", "diff-files", "diff-index", "status", "grep"}
    return False


def _xargs_options(pre):
    null, replace = False, None
    k = next((n for n, w in enumerate(pre) if _prog(w) == "xargs"), len(pre))
    args = pre[k + 1:]
    j = 0
    while j < len(args):
        a = args[j]
        if a in {"-0", "--null"} or re.fullmatch(r"-[0rtpx]*0[0rtpx]*", a):
            null = True
        elif a == "-I" and j + 1 < len(args):
            replace = args[j + 1]
            j += 1
        elif a.startswith("-I") and len(a) > 2:
            replace = a[2:]
        elif a in {"-i", "--replace"}:
            replace = "{}"
        elif a.startswith(("-i", "--replace=")):
            replace = a.split("=", 1)[1] if "=" in a else a[2:]
        j += 1
    return null, replace


ANSI_C_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f",
                  "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}


def _ansi_c_body(body):
    out, i = [], 0
    while i < len(body):
        ch = body[i]
        if ch != "\\" or i + 1 >= len(body):
            out.append(ch)
            i += 1
            continue
        nxt = body[i + 1]
        if nxt in ANSI_C_ESCAPES:
            out.append(ANSI_C_ESCAPES[nxt])
            i += 2
            continue
        m = None
        if nxt == "x":
            m = re.match(r"[0-9A-Fa-f]{1,2}", body[i + 2:])
            base, skip = 16, 2
        elif nxt in "uU":
            m = re.match(r"[0-9A-Fa-f]{1,%d}" % (4 if nxt == "u" else 8), body[i + 2:])
            base, skip = 16, 2
        elif nxt in "01234567":
            m = re.match(r"[0-7]{1,3}", body[i + 1:])
            base, skip = 8, 1
        if m:
            try:
                out.append(chr(int(m.group(), base)))
            except (ValueError, OverflowError):
                out.append(body[i:i + skip + len(m.group())])
            i += skip + len(m.group())
            continue
        if nxt == "c" and i + 2 < len(body):
            out.append(chr(ord(body[i + 2]) & 31))
            i += 3
            continue
        out.append(body[i:i + 2])
        i += 2
    return "".join(out)


PRINTF_SPEC = re.compile(r"%[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?([sbdiouxXcqfgeEaA%])")


def _printf_out(args):
    fmt, rest = args[0], list(args[1:])
    out = []
    for _ in range(64):
        used, pos = False, 0
        for m in PRINTF_SPEC.finditer(fmt):
            out.append(_ansi_c_body(fmt[pos:m.start()]))
            pos = m.end()
            if m.group(1) == "%":
                out.append("%")
                continue
            value = rest.pop(0) if rest else ""
            used = True
            out.append(_ansi_c_body(value) if m.group(1) == "b" else value)
        out.append(_ansi_c_body(fmt[pos:]))
        if not rest or not used:
            break
    return "".join(out)


LITERAL_BODY = re.compile(r"\s*(?:echo|printf|print)(?:\s[^$`()<>;&|\n]*)?")


LITERAL_CAT_HEREDOC = re.compile(r"\s*cat\s*<<-?\s*__hd8f_(\d+)__\s*")


def _unquoted_shell_text(body):
    out, quote, i = [], None, 0
    while i < len(body):
        ch = body[i]
        if quote == "'":
            quote = None if ch == "'" else quote
        elif quote == '"':
            if ch == "\\":
                i += 2
                continue
            if ch in "$`":
                out.append(ch)
            quote = None if ch == '"' else quote
        elif ch == "\\":
            i += 2
            continue
        elif ch in "'\"":
            quote = ch
        else:
            out.append(ch)
        i += 1
    return None if quote else "".join(out)


def _literal_output(body, heredocs=None):
    cat = LITERAL_CAT_HEREDOC.fullmatch(body) if heredocs else None
    if cat:
        k = int(cat.group(1))
        if k < len(heredocs) and (heredocs[k][0] or not re.search(r"[$`]", heredocs[k][1])):
            return heredocs[k][1].rstrip("\n")
        return None
    bare = _unquoted_shell_text(body)
    if bare is None or not LITERAL_BODY.fullmatch(bare):
        return None
    try:
        tokens = shlex.split(body)
    except ValueError:
        return None
    if not tokens:
        return None
    text = _echo_payload(tokens)
    return (text or "").rstrip("\n")


def _matching_paren(command, j):
    depth, quote, cases = 1, None, []
    while j < len(command):
        ch = command[j]
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"':
                j += 1
        elif ch in "'\"":
            quote = ch
        elif ch == "\\":
            j += 1
        elif (ch in "ce" and (j == 0 or command[j - 1] in " \t\n;&|(")
              and re.match(r"(?:case|esac)(?=[\s;&|)]|$)", command[j:])):
            if command.startswith("case", j):
                cases.append(depth)
            elif cases:
                cases.pop()
            j += 4
            continue
        elif ch == "(":
            depth += 1
        elif ch == ")":
            if cases and cases[-1] == depth:
                j += 1
                continue
            depth -= 1
            if not depth:
                return j
        j += 1
    return None


def _literal_assignments(command):
    scalars, arrays, positional = {}, {}, None
    for m in re.finditer(r"(?:^|(?<=[\s;&|(]))(?:(?:local|declare|typeset|export|readonly)\s+(?:-\w+\s+)*)?"
                         r"([A-Za-z_]\w*)=\(([^()$`]*)\)", command):
        arrays[m.group(1)] = _split_words(m.group(2))
    for segment in _segments(command):
        head = _prog(segment[0]) if segment else ""
        if head == "set" and segment[1:2] == ["--"]:
            if not any(ch in w for w in segment[2:] for ch in "$`"):
                positional = list(segment[2:])
            continue
        for word in segment:
            m = ASSIGN.fullmatch(word)
            if not m:
                if word in {"local", "declare", "typeset", "export", "readonly"} or word.startswith("-"):
                    continue
                if segment.index(word) > 0 and head not in {"local", "declare", "typeset", "export", "readonly"}:
                    break
                continue
            if m.group(1) in arrays or m.group(2).startswith("(") or any(ch in m.group(2) for ch in "$`"):
                continue
            scalars[m.group(1)] = m.group(2)
    return scalars, arrays, positional


VAR_REF = re.compile(r"\$(?:\{(?P<b>[^{}]*)\}|(?P<n>[A-Za-z_]\w*|[0-9@*]))")
VAR_BRACED = re.compile(r"(?P<name>[A-Za-z_]\w*|[0-9@*])(?:\[(?P<idx>[^\]]*)\])?(?:(?P<op>:?[-=])(?P<word>.*))?", re.S)


def _var_value(m, scalars, arrays, positional):
    if m.group("n") is not None:
        name, idx, op, word = m.group("n"), None, None, None
    else:
        b = VAR_BRACED.fullmatch(m.group("b"))
        if not b:
            return None
        name, idx, op, word = b.group("name"), b.group("idx"), b.group("op"), b.group("word")
    if name in {"@", "*"}:
        value = positional
    elif name.isdigit():
        value = positional[int(name) - 1] if positional and 0 < int(name) <= len(positional) else None
    elif name in arrays:
        elems = arrays[name]
        if idx is not None and idx.isdigit():
            # The literal array model only supports ASCII decimal indices.
            # Unicode digits need not be valid shell indices (and isdigit()
            # does not imply int() accepts them). Do not reinterpret them
            # as another index or silently treat them as a negative match.
            if not idx.isascii():
                raise ValueError("unsupported numeric array index")
            index = int(idx)
            value = elems[index] if index < len(elems) else ""
        else:
            value = list(elems)
    else:
        value = scalars.get(name)
    if op is not None and (value is None or (op.startswith(":") and value in ("", []))):
        try:
            return " ".join(shlex.split(word)) if word else ""
        except ValueError:
            return None
    return value


def _dquote(text):
    return re.sub(r'([\\"$`])', r"\\\1", text)


def _fields(value, quote, ifs):
    if quote == '"':
        if isinstance(value, list):
            return '" "'.join(_dquote(v) for v in value)
        return _dquote(value)
    if isinstance(value, list):
        parts = value
    else:
        parts = [f for f in re.split("[" + re.escape(ifs) + "]+", value) if f] if ifs else [value]
    return " ".join(shlex.quote(f) for f in parts)


def _literal_variants(command, heredocs=None):
    if "$" not in command and "`" not in command:
        return []
    scalars, arrays, positional = _literal_assignments(command)
    ifs = scalars.get("IFS", " \t\n")
    out, i, n, quote, changed = [], 0, len(command), None, False
    while i < n:
        ch = command[i]
        if quote == "'":
            out.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            out.append(command[i:i + 2])
            i += 2
            continue
        if quote is None and command.startswith("$'", i):
            j = i + 2
            while j < n and command[j] != "'":
                j += 2 if command[j] == "\\" else 1
            if j >= n:
                break
            out.append(shlex.quote(_ansi_c_body(command[i + 2:j])))
            i, changed = j + 1, True
            continue
        if ch == "'" and quote is None:
            quote = "'"
        elif ch == '"':
            quote = None if quote == '"' else '"'
        elif ch == "`":
            j = command.find("`", i + 1)
            text = _literal_output(command[i + 1:j], heredocs) if j > 0 else None
            if text is not None:
                out.append(_fields(text, quote, ifs))
                i, changed = j + 1, True
                continue
        elif command.startswith("$(", i) and not command.startswith("$((", i):
            j = _matching_paren(command, i + 2)
            text = _literal_output(command[i + 2:j], heredocs) if j is not None else None
            if text is not None:
                out.append(_fields(text, quote, ifs))
                i, changed = j + 1, True
                continue
        elif ch == "$":
            m = VAR_REF.match(command, i)
            value = _var_value(m, scalars, arrays, positional) if m else None
            if value is not None:
                out.append(_fields(value, quote, ifs))
                i, changed = m.end(), True
                continue
        out.append(ch)
        i += 1
    return ["".join(out)] if changed else []


def _alias_variants(command, segments):
    if "alias" not in command:
        return []
    names = {}
    for tokens in segments:
        if tokens and _prog(tokens[0]) == "alias":
            for word in tokens[1:]:
                if "=" in word and re.fullmatch(r"[A-Za-z0-9_.:+-]+", word.split("=", 1)[0]):
                    names[word.split("=", 1)[0]] = word.split("=", 1)[1]
    if not names:
        return []
    out = []
    for tokens in segments:
        if tokens and tokens[0] in names and names[tokens[0]].strip():
            out.append(names[tokens[0]] + " " + " ".join(w if re.fullmatch(r"~[\w./-]*", w) else shlex.quote(w)
                                                          for w in tokens[1:]))
    return out


def _heredoc_segment(segments, mark):
    for segment in segments:
        for token in segment:
            if mark not in token:
                continue
            if token != mark:
                m = re.search(r"(?:\$\(|`)([^()`]*?)<<-?\s*" + re.escape(mark), token)
                inner = _split_words(m.group(1)) if m else []
                if inner:
                    return inner + ["<<", mark]
            return segment
    return None


FUNC_DEF = re.compile(r"(?:^|(?<=[\s;&|(){]))(?:function\s+([A-Za-z_][\w.:-]*)\s*(?:\(\s*\))?"
                      r"|([A-Za-z_][\w.:-]*)\s*\(\s*\))\s*([{(])")


def _matching_brace(command, j):
    depth, quote = 1, None
    while j < len(command):
        ch = command[j]
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"':
                j += 1
        elif ch in "'\"":
            quote = ch
        elif ch == "\\":
            j += 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if not depth:
                return j
        j += 1
    return None


def _function_variants(command, segments):
    if "(" not in command and "function" not in command:
        return []
    bodies = {}
    for m in FUNC_DEF.finditer(command):
        j = (_matching_brace if m.group(3) == "{" else _matching_paren)(command, m.end())
        if j is not None:
            bodies[m.group(1) or m.group(2)] = command[m.end():j]
    out = []
    for tokens in segments if bodies else ():
        if tokens and tokens[0] in bodies and len(tokens) > 1:
            body = bodies[tokens[0]]
            bound = _rm_bind_positional(body, [tokens[0], body, *tokens])
            out.append(bound if bound is not None else body + " " + " ".join(shlex.quote(w) for w in tokens[1:]))
    return out


LINK_SOURCE = re.compile(r"\$\(\s*(?:command\s+-v|which|type\s+-[pP])\s+([\w.+-]+)\s*\)"
                         r"|`\s*(?:command\s+-v|which)\s+([\w.+-]+)\s*`|(?:\S*/)?([\w.+-]+)")


def _joined_substitutions(tokens):
    out = []
    for token in tokens:
        if out and (out[-1].count("$(") > out[-1].count(")") or out[-1].count("`") % 2):
            out[-1] += " " + token
        else:
            out.append(token)
    return out


def _symlink_variants(segments):
    links, out, changed = {}, [], False
    for tokens in segments:
        if tokens and _prog(tokens[0]) == "ln" and any(
                t == "--symbolic" or (t.startswith("-") and not t.startswith("--") and "s" in t) for t in tokens[1:]):
            args = [t for t in tokens[1:] if not t.startswith("-")]
            if len(args) == 2:
                name = args[1].rstrip("/")
                source = os.path.expanduser(args[0]) if args[0] == "~" or args[0].startswith("~/") else args[0]
                links[name] = os.path.normpath(os.path.join(os.path.dirname(name), source))
            continue
        new = []
        for t in tokens:
            hit = next((n for n in links if t.startswith(n + "/")), None)
            if hit is not None and tokens and _prog(tokens[0]) in DELETERS:
                t, changed = links[hit] + t[len(hit):], True
            new.append(t)
        out.append(new)
    return [" ; ".join(_git_join(t) for t in out if t)] if changed else []


def _link_variants(segments):
    names = {}
    for tokens in segments:
        if tokens and _prog(tokens[0]) in {"ln", "cp", "install"}:
            args = [t for t in _joined_substitutions(tokens[1:]) if not t.startswith("-")]
            if len(args) == 2:
                m = LINK_SOURCE.fullmatch(args[0])
                target = os.path.basename(args[1].rstrip("/"))
                if m and target:
                    names[target] = next(g for g in m.groups() if g)
    out = []
    for tokens in segments if names else ():
        if tokens and os.path.basename(tokens[0]) in names and _prog(tokens[0]) not in {"ln", "cp", "install"}:
            program = names[os.path.basename(tokens[0])]
            if program != os.path.basename(tokens[0]):
                out.append(_git_join([program, *tokens[1:]]))
    return out


GIT_CONFIG_FILES = {"HOME": ("/.gitconfig", "/.config/git/config"), "XDG_CONFIG_HOME": ("/git/config",),
                    "GIT_CONFIG_GLOBAL": ("",), "GIT_CONFIG_SYSTEM": ("",), "GIT_CONFIG": ("",)}
CONFIG_SECTION = re.compile(r'\s*\[\s*([A-Za-z0-9.-]+)(?:\s+"((?:[^"\\]|\\.)*)")?\s*\](.*)')
CONFIG_ENTRY = re.compile(r"([A-Za-z][A-Za-z0-9-]*)\s*(?:=\s*(.*))?$")


def _config_pairs(text):
    pairs, section = [], None
    for line in text.splitlines():
        m = CONFIG_SECTION.match(line)
        if m:
            section = m.group(1).lower() + ("." + m.group(2) if m.group(2) is not None else "")
            line = m.group(3)
        line = line.strip()
        if not line or line[0] in "#;" or section is None:
            continue
        m = CONFIG_ENTRY.match(line)
        if m:
            value = (m.group(2) if m.group(2) is not None else "true").strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            pairs.append(section + "." + m.group(1).lower() + "=" + value)
    return pairs


def _path_key(path, cwd):
    path = re.sub(r"^(?:\$\{PWD\}|\$PWD)(?=/|$)", cwd.rstrip("/") if cwd else ".", path)
    if path.startswith("~"):
        path = os.path.expanduser(path)
    if cwd and not os.path.isabs(path):
        path = os.path.join(cwd, path)
    return os.path.normpath(path)


def _written_files(segments, heredocs, cwd):
    files = {}
    for tokens in segments:
        if not tokens:
            continue
        name = _prog(tokens[0])
        targets, rest = [], []
        k = 0
        while k < len(tokens):
            if tokens[k] in (">", ">>", ">|") and k + 1 < len(tokens):
                targets.append((tokens[k + 1], tokens[k] == ">>"))
                k += 2
                continue
            rest.append(tokens[k])
            k += 1
        if name == "tee":
            targets += [(t, "-a" in tokens) for t in tokens[1:] if not t.startswith("-") and not HEREDOC_MARK.search(t)
                        and not HERESTRING.fullmatch(t) and t != "<<"]
        if not targets:
            continue
        if name in STDIN_PRODUCERS:
            text = _echo_payload(rest) or ""
            text = text if text.endswith("\n") or name == "printf" else text + "\n"
        elif name in {"cat", "tee"}:
            text = "\n".join([heredocs[int(m.group(1))][1] for t in rest for m in HEREDOC_MARK.finditer(t)
                              if int(m.group(1)) < len(heredocs)] + _herestring_split(rest)[1]) + "\n"
        else:
            continue
        for target, append in targets:
            key = _path_key(target, cwd)
            files[key] = (files.get(key, "") if append else "") + text
    return files


def _git_file_config_variants(segments, heredocs, cwd):
    if not any(t and _prog(t) == "git" for s in segments for t in s):
        return []
    files, env, out = None, {}, []
    for tokens in segments:
        i = _rm_command_index(tokens, None)
        assigns = dict(t.split("=", 1) for t in tokens[:i] if re.fullmatch(r"[A-Za-z_]\w*=.*", t, re.S))
        if i >= len(tokens) or _prog(tokens[i]) == "export":
            env.update(assigns)
            env.update(dict(t.split("=", 1) for t in tokens[i + 1:] if re.fullmatch(r"[A-Za-z_]\w*=.*", t, re.S)))
            continue
        if _prog(tokens[i]) != "git":
            continue
        local = {**env, **assigns}
        paths = [local[n] + suffix for n, suffixes in GIT_CONFIG_FILES.items() if n in local for suffix in suffixes]
        args = tokens[i + 1:]
        for k, a in enumerate(args):
            value = args[k + 1] if a == "-c" and k + 1 < len(args) else a[2:] if a.startswith("-c") and len(a) > 2 else ""
            if re.match(r"(?i)include(?:if\..*)?\.path=", value):
                paths.append(value.split("=", 1)[1])
        pairs = []
        for path in paths:
            if files is None:
                files = _written_files(segments, heredocs, cwd)
            key = _path_key(path, cwd)
            text = files.get(key)
            if text is None and cwd and os.path.isfile(key):
                try:
                    with open(key, encoding="utf-8", errors="replace") as handle:
                        text = handle.read(65536)
                except OSError:
                    text = None
            pairs += _config_pairs(text or "")
        if pairs:
            out.append(_git_join(["git", *[w for pair in pairs for w in ("-c", pair)], *args]))
    return out


PROCSUB_SCRIPT = re.compile(r"(?:^|(?<=[\s;&|({!]))(?:source|\.|(?:\S*/)?(?:ba|z|k|da|fi|mk|ya)?sh)(?:\s+-\S+)*\s+[<=]\(")


def _procsub_script_rule(command, cwd, depth):
    for m in PROCSUB_SCRIPT.finditer(command):
        j = _matching_paren(command, m.end())
        if j is None:
            continue
        body = command[m.end():j]
        text = _literal_output(body)
        if text:
            rule = destructive_rule(text, cwd, depth + 1, False)
            if rule:
                return rule
            if _shell_deletes(text):
                return DELEGATED_DELETE_RULE
        elif text is None and _risky(body):
            return TOO_COMPLEX_RULE
    return None


TOO_COMPLEX_RULE = "command-too-complex"
BLOCK_RULES = ("command-too-complex", "delegated-command-delete", "find-delete", "find-exec-delete", "git-alias-unparsed",
               "git-branch-force-delete", "git-checkout-discard", "git-clean-force", "git-force-push", "git-mv-force",
               "git-objects-prune", "git-push-delete", "git-read-tree-reset", "git-ref-delete", "git-reflog-expire",
               "git-reset-hard", "git-restore-worktree", "git-rm-force", "git-stash-drop", "git-submodule-force",
               "git-tag-delete", "git-worktree-remove-force", "interpreter-inline-delete", "rm-recursive-broad-target",
               "rm-recursive-git-dir", "rm-recursive-glob-budget-exceeded", "rm-recursive-glob-cwd-unknown",
               "rm-recursive-glob-too-wide", "rm-recursive-glob-unbounded", "rm-recursive-unparsed-target",
               "sandbox-apply-exit-71-repeat")
RISKY_WORD = re.compile(r"(?i)(?:^|[^\w.-])(?:rm|rmdir|unlink|shred|srm|git(?:-[a-z][a-z0-9-]*)?|xargs|rmtree|rimraf"
                        r"|removedirs|-delete|-exec(?:dir)?|-ok(?:dir)?)(?=[^\w-]|$)")


GIT_READ_ONLY = re.compile(r"(?i)git\s+(?:rev-parse|status|log|show|describe|ls-files|ls-tree|cat-file|show-ref"
                           r"|for-each-ref|merge-base|name-rev|blame|shortlog|version|--version|diff|grep"
                           r"|remote\s+(?:-v|show|get-url))(?=[^\w-]|$)")
LIMIT_DELETE_WORDS = re.compile(
    INLINE_DELETE_NAMES + r"|\bFile\s*\.\s*(?:delete|unlink)\b|\bDir\s*\.\s*(?:delete|unlink|rmdir)\b"
    r"|\bFileUtils\b|\bPathname\b[^\n]*\.\s*(?:delete|unlink|rmtree)\b|\bfile\s+delete\b"
    r"|\b(?:rm_rf|rm_r|rm_f|remove_dir|remove_entry\w*|safe_unlink|unlinkSync|rmSync|rmdirSync|removeItem\w*)\b"
    r"|(?i:(?:^|[;|{(\s&'\"])(?:Remove-Item|ri|del|erase|rd)\s+\S)|\bmethod\s*\(\s*:(?:delete|unlink)"
    r"|(?:::|\.)\s*Delete\s*\(")
LIMIT_DATA_OPTION = re.compile(r"""(?:^|(?<=\s))(?:%s)(?:=|\s+)(?:"(?:[^"\\$`]|\\.)*"|'[^']*')""" % "|".join(
    re.escape(o) for o in sorted((DATA_OPTIONS | GIT_DATA_OPTIONS) - {"<<<"}, key=len, reverse=True)))


def _risky(text):
    for m in RISKY_WORD.finditer(text):
        word = m.group(0) if m.group(0)[:1].isalpha() or m.group(0)[:1] == "-" else m.group(0)[1:]
        if word.lower() != "git" or not GIT_READ_ONLY.match(text, m.end() - 3):
            return True
    return bool(LIMIT_DELETE_WORDS.search(text) or INLINE_DELETE_CALLBACK.search(text))


def _limit_data_free(command):
    try:
        body, docs = _rm_heredocs(command)
        segments = _segments(body) if docs else []
    except (ValueError, IndexError, RecursionError):
        body, docs, segments = command, [], []
    kept = []
    for k, (quoted, text) in enumerate(docs):
        segment = _heredoc_segment(segments, RM_HEREDOC_MARK.format(k))
        if segment is None or not _rm_heredoc_is_data(segment, False, False) or (
                not quoted and re.search(r"[$`]", text)):
            kept.append(text)
    return LIMIT_DATA_OPTION.sub(" ", body) + "\n" + "\n".join(kept)


UNREAD_ANSI = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S)
UNREAD_ESCAPE = re.compile(r"\\(x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8}|[0-7]{1,3}|.)", re.S)
UNREAD_EXPANSION = re.compile(r"\$\{[^}]*\}|\$[A-Za-z_][A-Za-z0-9_]*|\$[@*#?!$0-9-]")
UNREAD_SUBST_AS_COMMAND = re.compile(r"(?:^|[;&|(\n`{])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*[\"']*(?:\$\(|`|<\()")
UNREAD_SEGMENT = re.compile(r"\$\(|<\(|>\(|[;&|(){}\n`]")
UNREAD_GLOB_TARGETS = ("rm", "srm", "rmdir", "unlink", "shred", "git", "xargs", "find", "fd", "eval", "source")
UNREAD_CODE_RUNNERS = frozenset(("eval", "source", ".", "osascript")) | AWKS
UNREAD_LAUNCHERS = frozenset(("run", "script", "sandbox-exec", "flock", "repeat"))


def _unread_plain(text):
    """The text with shell quoting taken away: $'...' escapes decoded, quotes, backslashes and $-expansions removed.
    Used only when a command could not be read to the end, so that a word spelled with quotes (g''it), a backslash
    or an escape ($'\\x67it') is still seen as that word."""
    def ansi(m):
        def one(e):
            s = e.group(1)
            try:
                if s[0] in "xuU":
                    return chr(int(s[1:], 16))
                if s[0] in "01234567":
                    return chr(int(s, 8))
            except (ValueError, OverflowError):
                return ""
            return {"n": "\n", "t": "\t", "r": "\r"}.get(s, s)
        return UNREAD_ESCAPE.sub(one, m.group(1))
    text = UNREAD_ANSI.sub(ansi, text)
    text = UNREAD_EXPANSION.sub("", text)
    return text.replace("\\\n", "").replace("\\", "").replace("'", "").replace('"', "")


def _unread_runs_code(text):
    """True when an unread command may run code the guard did not read: the output of a command substitution used
    as a command, or a segment whose program (after wrappers and launchers such as `uv run`) is a shell,
    PowerShell, an interpreter, awk, osascript, eval or source, or a program name with glob characters that matches a program of a rule."""
    if UNREAD_SUBST_AS_COMMAND.search(text):
        return True
    for segment in UNREAD_SEGMENT.split(text):
        words = segment.split()
        i = 0
        while i < len(words):
            word = words[i]
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", word, re.S) or word.startswith("-") or word.isdigit():
                i += 1
                continue
            name = word.rsplit("/", 1)[-1].lower()
            if name in WRAPPERS or name in LAUNCHER_RUN or name in UNREAD_LAUNCHERS:
                i += 1
                continue
            if (name in SHELLS or name in SHELL_LIKE or name in UNREAD_CODE_RUNNERS or INTERPRETERS.match(name)
                    or (set(name) & set("?*[") and any(fnmatch.fnmatchcase(p, name) for p in UNREAD_GLOB_TARGETS))):
                return True
            break
    return False


def _limit_rule(command, rm_budget=True):
    # A command the guard could not read to the end. Besides the plain words of the rules, refuse it when the same
    # words appear once shell quoting is taken away, or when it may run code the guard did not read; the full
    # reading refuses such commands, so a limit of the reading does not let them through.
    text = _limit_data_free(command)
    plain = _unread_plain(text)
    if rm_budget and (RM_ANY_WORD.search(text) or RM_ANY_WORD.search(plain)):
        return "rm-recursive-glob-budget-exceeded"
    if not rm_budget and (_rm_looks_recursive_force(text) or _rm_looks_recursive_force(plain)):
        return "rm-recursive-unparsed-target"
    return TOO_COMPLEX_RULE if _risky(text) or _risky(plain) or _unread_runs_code(plain) else None


def _budget_rule():
    frames = _RM_STATE["frames"]
    return _limit_rule(frames[0][0]) if frames else "rm-recursive-glob-budget-exceeded"


def _segment_span(command, pos):
    start, quote, j = 0, None, 0
    while j < pos:
        ch = command[j]
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"':
                j += 1
        elif ch in "'\"":
            quote = ch
        elif ch == "\\":
            j += 1
        elif ch in ";&|\n(":
            start = j + 1
        j += 1
    end, quote, j = len(command), None, pos
    while j < len(command):
        ch = command[j]
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"':
                j += 1
        elif ch in "'\"":
            quote = ch
        elif ch == "\\":
            j += 1
        elif ch == "(":
            k = _matching_paren(command, j + 1)
            j = k if k is not None else len(command)
        elif ch in ";&|\n)":
            end = j
            break
        j += 1
    return start, end


PROCSUB_STDIN = re.compile(r"\d*<\s*<\(")


def _procsub_stdin_variants(command):
    out = []
    for m in PROCSUB_STDIN.finditer(command):
        j = _matching_paren(command, m.end())
        if j is None:
            continue
        start, _ = _segment_span(command, m.start())
        _, end = _segment_span(command, j + 1)
        consumer = command[start:m.start()] + " " + command[j + 1:end]
        if consumer.strip():
            out.append(command[m.end():j] + " | " + consumer.strip())
    return out


GIT_ENV_PAIR = re.compile(r"GIT_CONFIG_(KEY|VALUE)_(\d+)=(.*)", re.S)


def _git_env_variants(segments):
    keys, values, params = {}, {}, []
    for segment in segments:
        for token in segment:
            m = GIT_ENV_PAIR.fullmatch(token)
            if m:
                (keys if m.group(1) == "KEY" else values)[m.group(2)] = m.group(3)
            elif token.startswith("GIT_CONFIG_PARAMETERS="):
                params.extend(w for w in _split_words(token.split("=", 1)[1]) if "=" in w)
    pairs = [keys[n] + "=" + values.get(n, "") for n in sorted(keys)] + params
    if not pairs:
        return []
    out = []
    for segment in segments:
        i = _rm_command_index(segment, None)
        if i < len(segment) and (_prog(segment[i]) == "git" or _prog(segment[i]).startswith("git-")):
            options = [w for pair in pairs for w in ("-c", pair)]
            head = ["git", _prog(segment[i])[4:]] if _prog(segment[i]).startswith("git-") else ["git"]
            out.append(_git_join(head[:1] + options + head[1:] + segment[i + 1:]))
    return out


def destructive_rule(command, cwd="", depth=0, cwd_known=True):
    if depth or _RM_STATE["deadline"] is not None:
        return _destructive_rule(command, cwd, depth, cwd_known)
    deadline = time.monotonic() + RM_GLOB_BUDGET_S
    outcome = {}

    def work():
        _RM_STATE["deadline"] = deadline
        try:
            outcome["rule"] = _destructive_rule(command, cwd, depth, cwd_known)
        except Exception as error:
            outcome["error"] = error

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(max(0.0, deadline - time.monotonic()) + 0.1)
    if worker.is_alive():
        return _limit_rule(command)
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("rule")


def _destructive_rule(command, cwd="", depth=0, cwd_known=True):
    if "\x00" in command:
        command = command.split("\x00", 1)[0]
    if depth > RM_NESTED_LIMIT:
        return _limit_rule(command, False)
    import time
    top = _RM_STATE["deadline"] is None
    if top:
        _RM_STATE["deadline"] = time.monotonic() + RM_GLOB_BUDGET_S
    outer = _RM_STATE["frames"]
    try:
        if len(command) > RM_TEXT_LIMIT or sum(1 for _ in RM_WORD.finditer(command)) > RM_WORD_LIMIT:
            return _limit_rule(command)
        if _rm_over_budget():
            return _budget_rule() if outer else _limit_rule(command)
        original = command
        command, heredocs = _rm_heredocs(command)
        command = _shell_normalize(command)
        segments = _segments(command)
        if not segments and command.strip():
            return _limit_rule(original, False)
        raw_segments = _segments(command, posix=False)
        _RM_STATE["frames"] = outer + ((original, original),)
        for body in _rm_substitutions(command):
            rule = destructive_rule(body, cwd, depth + 1, False)
            if rule:
                return rule
        rule = _stdin_rule(command, heredocs, cwd, depth)
        if rule:
            return rule
        aligned = len(raw_segments) == len(segments)
        stdin_shell = _rm_stdin_shell(segments)
        opaque = _rm_opaque_command_word(segments, raw_segments) if heredocs else False
        data_free = [command]
        for k, (quoted, body) in enumerate(heredocs):
            if _rm_over_budget():
                return _budget_rule()
            mark = RM_HEREDOC_MARK.format(k)
            segment = _heredoc_segment(segments, mark)
            rule = (_rm_heredoc_rule(quoted, body, segment, opaque, stdin_shell, cwd, depth) if segment is not None
                    else destructive_rule(body, cwd, depth + 1, False))
            if rule:
                return rule
            if segment is None or not _rm_heredoc_is_data(segment, opaque, stdin_shell):
                data_free.append(body)
        assigns = " ".join(t.split("=", 1)[1] for seg in segments for t in seg
                           if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", t, re.S))
        for variant in (_literal_variants(command, heredocs) + _alias_variants(command, segments)
                        + _procsub_stdin_variants(command) + _git_env_variants(segments)
                        + _function_variants(command, segments) + _link_variants(segments) + _symlink_variants(segments)
                        + _git_file_config_variants(segments, heredocs, cwd)):
            rule = destructive_rule(variant, cwd, depth + 1, cwd_known)
            if rule:
                return rule
        rule = _procsub_script_rule(command, cwd, depth)
        if rule:
            return rule
        cwds = [cwd]
        for index, segment in enumerate(segments):
            if _rm_over_budget():
                return _budget_rule()
            raw = raw_segments[index] if aligned and len(raw_segments[index]) == len(segment) else None
            i = _rm_command_index(segment, raw)
            for code in _env_code(segment, i):
                rule = destructive_rule(code, cwd, depth + 1, False)
                if rule:
                    return rule
                if _shell_deletes(code):
                    return DELEGATED_DELETE_RULE
            if i >= len(segment):
                continue
            tokens = segment[i:]
            raw_tokens = raw[i:] if raw is not None else None
            first = cwd_known and index == 0 and i == 0
            for k, here in enumerate(cwds):
                saved = _RM_STATE["anchors"]
                _RM_STATE["anchors"] = saved + ((cwd,) if k else ())
                try:
                    rule = _segment_rule(tokens, raw_tokens, here, first and k == 0, i > 0, depth, cwd_known,
                                         stdin_shell, assigns, original)
                finally:
                    _RM_STATE["anchors"] = saved
                if rule:
                    return rule
            moved = _cd_target(tokens, cwds[-1]) if cwd_known and cwd else None
            if moved and moved not in cwds and len(cwds) < 4:
                cwds.append(moved)
        _RM_STATE["frames"] = outer + ((original, "\n".join(data_free)),)
        return _rm_scan_strings(command, segments, cwd, depth)
    finally:
        _RM_STATE["frames"] = outer
        if top:
            _RM_STATE["deadline"] = None


def _git_long(args, *names, minimum=1):
    for a in args:
        if a == "--":
            return False
        if a.startswith("--"):
            word = a[2:].split("=", 1)[0]
            if any(word == n or (len(word) >= minimum and n.startswith(word)) for n in names):
                return True
    return False


def _git_long_values(args, *names):
    out = []
    for k, a in enumerate(args):
        if a == "--":
            break
        if a.startswith("--"):
            word, eq, value = a[2:].partition("=")
            if word and any(n.startswith(word) for n in names):
                out.append(value if eq else (args[k + 1] if k + 1 < len(args) else ""))
    return out


def _git_short(args, letter, value_letters=""):
    for a in args:
        if a == "--":
            return False
        if a.startswith("-") and not a.startswith("--") and len(a) > 1:
            for ch in a[1:]:
                if ch == letter:
                    return True
                if ch in value_letters:
                    break
    return False


def _git_positionals(args, value_options=(), value_letters=""):
    out, skip, ended = [], False, False
    for a in args:
        if skip:
            skip = False
            continue
        if not ended and a == "--":
            ended = True
            continue
        if not ended and a.startswith("--"):
            skip = "=" not in a and a.split("=", 1)[0] in value_options
            continue
        if not ended and a.startswith("-") and len(a) > 1:
            letters = a[1:]
            for k, ch in enumerate(letters):
                if ch in value_letters:
                    skip = k == len(letters) - 1
                    break
            continue
        out.append(a)
    return out


def _git_existing_path(args, cwd):
    if not cwd:
        return False
    for a in args:
        if a == "--" or a.startswith("-"):
            continue
        try:
            if os.path.lexists(os.path.join(cwd, a)):
                return True
        except (OSError, ValueError):
            continue
    return False


GIT_COMMANDS = frozenset((
    "add am annotate apply archive backfill bisect blame branch bugreport bundle cat-file check-attr check-ignore "
    "check-mailmap check-ref-format checkout checkout-index cherry cherry-pick citool clean clone column commit "
    "commit-graph commit-tree config count-objects credential credential-cache credential-osxkeychain credential-store "
    "daemon describe diagnose diff diff-files diff-index diff-pairs diff-tree difftool fast-export fast-import fetch "
    "fetch-pack filter-branch fmt-merge-msg for-each-ref for-each-repo format-patch fsck fsck-objects gc "
    "get-tar-commit-id grep gui hash-object help history hook http-backend http-fetch http-push imap-send index-pack "
    "init init-db interpret-trailers last-modified log ls-files ls-remote ls-tree mailinfo mailsplit maintenance merge "
    "merge-base merge-file merge-index merge-octopus merge-one-file merge-ours merge-recursive merge-recursive-ours "
    "merge-recursive-theirs merge-resolve merge-subtree merge-tree mergetool mktag mktree multi-pack-index mv name-rev "
    "notes p4 pack-objects pack-redundant pack-refs patch-id pickaxe prune prune-packed pull push quiltimport range-diff "
    "read-tree rebase receive-pack reflog refs remote remote-ext remote-fd remote-ftp remote-ftps remote-http "
    "remote-https repack replace replay repo request-pull rerere reset restore rev-list rev-parse revert rm send-email "
    "send-pack shell shortlog show show-branch show-index show-ref sparse-checkout stage stash status stripspace "
    "submodule subtree svn switch symbolic-ref tag unpack-file unpack-objects update-index update-ref "
    "update-server-info upload-archive upload-pack var verify-commit verify-pack verify-tag version whatchanged "
    "worktree write-tree").split())
GIT_GLOBAL_VALUE = frozenset(("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix",
                              "--attr-source"))
GIT_EXEC_KEY = re.compile(r"alias\..+|core\.(?:pager|editor|sshcommand|askpass|fsmonitor|hookspath)|sequence\.editor"
                          r"|pager\..+|diff\.external|diff\..+\.(?:textconv|command)|merge\..+\.driver"
                          r"|filter\..+\.(?:clean|smudge|process)|credential(?:\..+)?\.helper|gpg(?:\..+)?\.program"
                          r"|difftool\..+\.cmd|mergetool\..+\.cmd|uploadpack\.packobjectshook|remote\..+\.(?:uploadpack|receivepack)"
                          r"|core\.(?:gitproxy|alternaterefscommand)|sendemail\.(?:sendmailcmd|tocmd|cccmd|headercmd)"
                          r"|interactive\.difffilter|man\..+\.cmd|browser\..+\.cmd")
GIT_BANG_KEY = re.compile(r"submodule\..+\.update")
GIT_PERIOD = re.compile(r"(\d+)[ .]*(second|minute|hour|day|week)s?[ .]*ago")
GIT_PERIOD_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
GIT_PRUNE_KEYS = frozenset(("gc.pruneexpire", "gc.reflogexpire", "gc.reflogexpireunreachable",
                            "gc.worktreepruneexpire", "gc.rerereresolved", "gc.rerereunresolved"))
GIT_CONFIG_VALUE_OPTIONS = frozenset(("--file", "--blob", "--type", "--default", "--comment", "--value", "-f"))
GIT_CONFIG_ACTIONS = frozenset(("get", "set", "unset", "list", "rename-section", "remove-section", "edit"))
GIT_DEPTH_LIMIT = 4


def _git_split(tokens):
    configs, i = [], 1
    while i < len(tokens):
        t = tokens[i]
        if t == "-c" and i + 1 < len(tokens):
            configs.append(tokens[i + 1])
            i += 2
            continue
        if t.startswith("--config-env="):
            configs.append(t.split("=", 1)[1].partition("=")[0] + "=")
            i += 1
            continue
        if t in GIT_GLOBAL_VALUE:
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        return t, tokens[i + 1:], configs
    return None, [], configs


def _git_config_get(cwd, key):
    import subprocess
    try:
        proc = subprocess.run(["git", *(["-C", cwd] if cwd else []), "config", "--get", key], capture_output=True,
                              text=True, timeout=1.0, stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def _git_join(words):
    return " ".join(shlex.quote(w) for w in words)


DELEGATED_DELETE_RULE = "delegated-command-delete"


def _delegated_rule(command, cwd, depth):
    rule = destructive_rule(command, cwd, depth + 1, False)
    return rule or (DELEGATED_DELETE_RULE if _shell_deletes(command) else None)


def _git_alias_rule(value, args, cwd, depth, configs=()):
    if value.startswith("!"):
        return _delegated_rule(value[1:] + (" " + _git_join(args) if args else ""), cwd, depth)
    try:
        words = shlex.split(value)
    except ValueError:
        return "git-alias-unparsed"
    given = [w for c in configs if c.casefold().startswith("alias.") for w in ("-c", c)]
    return _git_rule(["git", *given, *words, *args], cwd, depth + 1)


def _git_config_value_rule(key, value, cwd, depth):
    key = key.casefold()
    if key.startswith("alias.") and value:
        return _git_alias_rule(value, [], cwd, depth)
    if GIT_EXEC_KEY.fullmatch(key) and value:
        return _delegated_rule(value.lstrip("!"), cwd, depth)
    if GIT_BANG_KEY.fullmatch(key) and value.startswith("!"):
        return _delegated_rule(value[1:], cwd, depth)
    period = GIT_PERIOD.fullmatch(value.strip().casefold())
    if key in GIT_PRUNE_KEYS and (value.strip().casefold() in {"now", "all", "0"} or (
            period and int(period.group(1)) * GIT_PERIOD_SECONDS[period.group(2)] < 14 * 86400)):
        return "git-objects-prune"
    if key == "clean.requireforce" and value.strip().casefold() in {"false", "no", "off", "0"}:
        return "git-clean-force"
    return None


def _git_rule(tokens, cwd="", depth=0):
    if depth > GIT_DEPTH_LIMIT:
        return "git-alias-unparsed"
    sub, args, configs = _git_split(tokens)
    aliases, unforced_clean = {}, False
    for item in configs:
        key, _, value = item.partition("=")
        if key.casefold().startswith("alias."):
            aliases[key[6:]] = value
            continue
        rule = _git_config_value_rule(key, value, cwd, depth)
        if rule == "git-objects-prune" and sub not in {"gc", "maintenance", "reflog", "prune", "repack"}:
            rule = None
        if rule == "git-clean-force":
            unforced_clean, rule = True, None
        if rule:
            return rule
    if sub is None:
        return None
    if sub not in GIT_COMMANDS:
        value = aliases.get(sub)
        if value is None and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", sub):
            value = _git_config_get(cwd, "alias." + sub)
        return _git_alias_rule(value, args, cwd, depth, configs) if value else None
    head = args[:args.index("--")] if "--" in args else args
    if any(a in {"-h", "--help"} for a in head):
        return None
    if sub == "clean" and unforced_clean and not (
            _git_short(args, "n", "eX") or _git_long(args, "dry-run") or _git_short(args, "i", "eX")
            or _git_long(args, "interactive")):
        return "git-clean-force"
    check = GIT_CHECKS.get(sub)
    return check(args, cwd, depth) if check else None


def _git_reset(args, cwd, depth):
    return "git-reset-hard" if _git_long(args, "hard") else None


def _git_checkout(args, cwd, depth):
    if "--" in args and args.index("--") + 1 < len(args):
        return "git-checkout-discard"
    if (_git_short(args, "f", "bBt") or _git_short(args, "p", "bBt")
            or _git_long(args, "force", "pathspec-from-file", "patch")):
        return "git-checkout-discard"
    branching = _git_short(args, "b") or _git_short(args, "B") or _git_long(args, "orphan")
    if not branching and (any(_broad_pathspec(a) for a in args) or _git_existing_path(args, cwd)):
        return "git-checkout-discard"
    return None


def _git_switch(args, cwd, depth):
    if _git_short(args, "f", "cC") or _git_long(args, "discard-changes", "force"):
        return "git-checkout-discard"
    return None


def _git_checkout_index(args, cwd, depth):
    if (_git_short(args, "f") or _git_long(args, "force")) and not _git_long(args, "prefix"):
        return "git-checkout-discard"
    return None


def _git_restore(args, cwd, depth):
    staged = _git_short(args, "S", "s") or _git_long(args, "staged")
    working_files = _git_short(args, "W", "s") or _git_long(args, "worktree")
    return "git-restore-worktree" if not staged or working_files else None


def _git_clean(args, cwd, depth):
    if _git_short(args, "n", "eX") or _git_long(args, "dry-run"):
        return None
    if _git_short(args, "f", "eX") or _git_long(args, "force"):
        return "git-clean-force"
    if not (_git_short(args, "i", "eX") or _git_long(args, "interactive")):
        value = _git_config_get(cwd, "clean.requireForce")
        if value is not None and value.casefold() in {"false", "no", "off", "0"}:
            return "git-clean-force"
    return None


GIT_PUSH_VALUE_OPTIONS = {"--repo", "--receive-pack", "--exec", "--push-option", "-o", "--recurse-submodules"}


def _git_push_forced(args):
    skip, ended = False, False
    for a in args:
        if skip:
            skip = False
            continue
        if not ended and a == "--":
            ended = True
            continue
        if not ended and a.startswith("--"):
            word = a[2:].split("=", 1)[0]
            if word and any(n.startswith(word) for n in ("force", "force-with-lease", "force-if-includes")):
                return True
            skip = "=" not in a and a in GIT_PUSH_VALUE_OPTIONS
            continue
        if not ended and a.startswith("-") and len(a) > 1:
            for k, ch in enumerate(a[1:], 1):
                if ch == "f":
                    return True
                if ch == "o":
                    skip = k == len(a) - 1
                    break
            continue
        if a.startswith("+"):
            return True
    return False


def _git_push(args, cwd, depth):
    if _git_short(args, "n", "o") or _git_long(args, "dry-run"):
        return None
    if _git_push_forced(args):
        return "git-force-push"
    if _git_short(args, "d", "o") or _git_long(args, "delete", "mirror", "prune"):
        return "git-push-delete"
    if any(re.fullmatch(r"\+?:\S*", a) and a not in {":", "+:"}
           for a in _git_positionals(args, GIT_PUSH_VALUE_OPTIONS, "o")):
        return "git-push-delete"
    return None


def _git_branch(args, cwd, depth):
    delete = force = move = False
    for a in args:
        if a == "--":
            break
        if a.startswith("--"):
            name = a[2:].split("=", 1)[0]
            if name and "delete".startswith(name):
                delete = True
            elif name and "force".startswith(name):
                force = True
            elif name and ("move".startswith(name) or "copy".startswith(name)):
                move = True
        elif a.startswith("-") and len(a) > 1:
            for ch in a[1:]:
                if ch in "DMC":
                    return "git-branch-force-delete"
                if ch == "d":
                    delete = True
                elif ch == "f":
                    force = True
                elif ch in "mc":
                    move = True
                elif ch == "u":
                    break
    return "git-branch-force-delete" if force and (delete or move) else None


def _git_tag(args, cwd, depth):
    if _git_short(args, "d", "mFuc") or _git_short(args, "f", "mFuc") or _git_long(args, "delete", "force"):
        return "git-tag-delete"
    return None


def _git_rm(args, cwd, depth):
    if _git_short(args, "n") or _git_long(args, "dry-run"):
        return None
    return "git-rm-force" if _git_short(args, "f") or _git_long(args, "force") else None


def _git_mv(args, cwd, depth):
    if not (_git_short(args, "f") or _git_long(args, "force")) or not cwd:
        return None
    paths = _git_positionals(args)
    if len(paths) < 2:
        return None
    target = os.path.join(cwd, paths[-1])
    try:
        if not os.path.lexists(target) or os.path.isdir(target):
            return None
        if any(os.path.lexists(os.path.join(cwd, p)) and os.path.samefile(os.path.join(cwd, p), target)
               for p in paths[:-1]):
            return None
    except (OSError, ValueError):
        return "git-mv-force"
    return "git-mv-force"


def _git_stash(args, cwd, depth):
    return "git-stash-drop" if args[:1] and args[0] in {"drop", "clear"} else None


def _git_update_ref(args, cwd, depth):
    return "git-ref-delete" if _git_short(args, "d") or _git_long(args, "delete", "stdin") else None


def _git_symbolic_ref(args, cwd, depth):
    return "git-ref-delete" if _git_short(args, "d") or _git_long(args, "delete") else None


def _git_reflog(args, cwd, depth):
    words = _git_positionals(args)
    if words[:1] == ["drop"]:
        return "git-reflog-expire"
    if _git_short(args, "n") or _git_long(args, "dry-run"):
        return None
    if words[:1] == ["delete"]:
        return "git-reflog-expire"
    if words[:1] == ["expire"]:
        values = _git_long_values(args, "expire", "expire-unreachable")
        if any(v.strip().casefold() != "never" for v in values):
            return "git-reflog-expire"
    return None


def _git_refs(args, cwd, depth):
    words = _git_positionals(args, ("--ref-format",))
    return "git-reflog-expire" if words[:1] == ["migrate"] and _git_long(args, "no-reflog") else None


def _git_gc(args, cwd, depth):
    values = _git_long_values([a for a in args if "=" in a or not a.startswith("--prune")], "prune")
    if any(v.strip().casefold() not in {"", "never"} for v in values):
        return "git-objects-prune"
    return None


def _git_prune(args, cwd, depth):
    return None if _git_short(args, "n") or _git_long(args, "dry-run") else "git-objects-prune"


def _git_repack(args, cwd, depth):
    keep = _git_short(args, "A") or _git_short(args, "k") or _git_long(args, "keep-unreachable", "cruft")
    if _git_short(args, "a") and _git_short(args, "d") and not keep:
        return "git-objects-prune"
    if any(v.strip().casefold() not in {"", "never"} for v in _git_long_values(args, "cruft-expiration")):
        return "git-objects-prune"
    return None


def _git_worktree(args, cwd, depth):
    words = _git_positionals(args)
    if words[:1] == ["remove"] and (_git_short(args, "f") or _git_long(args, "force")):
        return "git-worktree-remove-force"
    return None


def _git_read_tree(args, cwd, depth):
    return "git-read-tree-reset" if _git_long(args, "reset") else None


def _git_submodule(args, cwd, depth):
    words = _git_positionals(args, ("--reference", "--depth", "--jobs", "--name", "--branch"), "bj")
    if words[:1] in (["deinit"], ["update"]) and (_git_short(args, "f", "bj") or _git_long(args, "force")):
        return "git-submodule-force"
    if "foreach" in args:
        rest = [a for a in args[args.index("foreach") + 1:] if a not in {"--recursive", "-q", "--quiet"}]
        if rest:
            return _delegated_rule(rest[0] if len(rest) == 1 else _git_join(rest), cwd, depth)
    return None


def _git_shell_options(args, cwd, depth, names, letters="", stop_letters=""):
    for k, a in enumerate(args):
        if a == "--":
            break
        code = None
        if a.startswith("--"):
            word, eq, value = a[2:].partition("=")
            if word and any(n.startswith(word) for n in names):
                code = value if eq else (args[k + 1] if k + 1 < len(args) else "")
        elif letters and a.startswith("-") and len(a) > 1:
            for j, ch in enumerate(a[1:], 1):
                if ch in letters:
                    code = a[j + 1:] or (args[k + 1] if k + 1 < len(args) else "")
                    break
                if ch in stop_letters:
                    break
        if code:
            rule = _delegated_rule(code, cwd, depth)
            if rule:
                return rule
    return None


def _git_rebase(args, cwd, depth):
    return _git_shell_options(args, cwd, depth, ("exec",), "x", "sXC")


def _git_bisect(args, cwd, depth):
    words = _git_positionals(args)
    if words[:1] == ["run"] and len(args) > args.index("run") + 1:
        return _delegated_rule(_git_join(args[args.index("run") + 1:]), cwd, depth)
    return None


def _git_filter_branch(args, cwd, depth):
    return _git_shell_options(args, cwd, depth, ("tree-filter", "index-filter", "msg-filter", "commit-filter",
                                                 "parent-filter", "tag-name-filter", "env-filter"))


def _git_difftool(args, cwd, depth):
    return _git_shell_options(args, cwd, depth, ("extcmd",), "x", "t")


def _git_grep(args, cwd, depth):
    for a in args:
        if a == "--":
            break
        code = (a.split("=", 1)[1] if a.startswith("--open-files-in-pager=") else a[2:]
                if a.startswith("-O") and len(a) > 2 else None)
        rule = _delegated_rule(code, cwd, depth) if code else None
        if rule:
            return rule
    return None


def _git_config(args, cwd, depth):
    words = _git_positionals(args, GIT_CONFIG_VALUE_OPTIONS, "f")
    if words[:1] == ["set"]:
        words = words[1:]
    elif words[:1] and words[0] in GIT_CONFIG_ACTIONS:
        return None
    if len(words) >= 2:
        return _git_config_value_rule(words[0], words[1], cwd, depth)
    return None


GIT_CHECKS = {
    "reset": _git_reset, "checkout": _git_checkout, "switch": _git_switch, "checkout-index": _git_checkout_index,
    "restore": _git_restore, "clean": _git_clean, "push": _git_push, "send-pack": _git_push, "branch": _git_branch,
    "tag": _git_tag, "rm": _git_rm, "mv": _git_mv, "stash": _git_stash, "update-ref": _git_update_ref,
    "symbolic-ref": _git_symbolic_ref, "reflog": _git_reflog, "refs": _git_refs, "gc": _git_gc, "prune": _git_prune,
    "repack": _git_repack, "worktree": _git_worktree, "read-tree": _git_read_tree, "submodule": _git_submodule,
    "rebase": _git_rebase, "bisect": _git_bisect, "filter-branch": _git_filter_branch, "difftool": _git_difftool,
    "mergetool": _git_difftool, "config": _git_config, "grep": _git_grep,
}


def _broad_pathspec(arg):
    return (arg in {".", "./", ":/", ":", "*"} or arg.startswith(("./", ":/", ":(", "../"))
            or (not arg.startswith("-") and any(ch in arg for ch in "*?[")))


def handle(event, started_at=None):
    if MODE == "off":
        return
    kind = event.get("hook_event_name")
    if kind == "SessionStart":
        retry_enabled = _rule_enabled("retry")
        rules = ("session-context", "retry") if retry_enabled else ("session-context",)
        context = SESSION_CONTEXT + ENVIRONMENT_SCOPE_CONTEXT + (RETRY_SESSION_CONTEXT if retry_enabled else "")
        _record(event, rules, "context", started_at)
        _write_json({"hookSpecificOutput": {"hookEventName": kind, "additionalContext": context}})
        return
    if kind == "UserPromptSubmit":
        prompt = unicodedata.normalize("NFKC", str(event.get("prompt", ""))).replace("\u200b", " ")
        if len("".join(prompt.split())) < 12:
            return
        matched = _prompt_matches(prompt)
        if not matched:
            return
        names = [name for name, _ in matched]
        context = ("Guarded Auto Skills reminders (not proof and not a block):\n- " +
                   "\n- ".join(m for _, m in matched))
        _record(event, names, "context", started_at)
        _write_json({"hookSpecificOutput": {"hookEventName": kind, "additionalContext": context}})
        return
    if kind in {"PostToolUse", "PostToolUseFailure"} and event.get("tool_name") == "Bash":
        if not _sandbox_refusal(event):
            return
        remembered = _remember_sandbox_refusal(event)
        rule = "sandbox-apply-refusal-recorded" if remembered else "sandbox-apply-refusal-unpersisted"
        _record(event, (rule,), "context", started_at)
        context = (
            ("[Guarded Auto Skills] this Bash command ended with a sandbox refusal before its payload started (exit code 71, "
         "sandbox_apply: Operation not permitted). " + ENVIRONMENT_SCOPE_CONTEXT.lstrip() + " "
         + (("Its fingerprint was stored (no command text); the repeat rule is turned off, so a repeat is not refused."
             if SANDBOX_REFUSAL_RULE in DISABLED_CONTROLS else
             "Its fingerprint was stored (no command text); in shadow mode a repeat gets a warning, not a refusal."
             if MODE == "shadow" else
             "Its fingerprint was stored (no command text); the guard refuses the same command again in this session.")
            if remembered else
            "Its fingerprint could not be stored, so a repeat will not be refused."))
        )
        _write_json({"hookSpecificOutput": {"hookEventName": kind, "additionalContext": context}})
        return
    if kind == "PreToolUse" and event.get("tool_name") == "Bash":
        try:
            command = str((event.get("tool_input") or {}).get("command", ""))
            rule = destructive_rule(command, str(event.get("cwd", "")))
            if not rule and _remembered_sandbox_refusal(event):
                rule = SANDBOX_REFUSAL_RULE
        except Exception as exc:
            # An analyser failure is not a negative match. In enforce mode no
            # command may proceed on the strength of an incomplete analysis.
            # Shadow remains nonblocking; off has already returned above.
            reason = "[Guarded Auto Skills] command analysis failed; the command was not verified."
            shadow = MODE == "shadow"
            if shadow:
                _write_json({"hookSpecificOutput": {
                    "hookEventName": kind,
                    "additionalContext": reason + " Shadow mode does not block.",
                }})
            else:
                _write_json({"hookSpecificOutput": {
                    "hookEventName": kind,
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason + " The command was blocked because protection could not decide.",
                }})
            _diagnostic("hook_unhandled_error", error_type=type(exc).__name__,
                        fields=_exception_fields(exc), fail_mode="open" if shadow else "closed")
            return
        if not rule:
            return
        if rule == SANDBOX_REFUSAL_RULE:
            reason = (
                '[Guarded Auto Skills] blocked by rule sandbox-apply-exit-71-repeat: this exact command already ended with a sandbox refusal (exit code 71, sandbox_apply: Operation not permitted) before its payload started, in this session. It stays refused for the same command text; change the command or the environment, or allow the repeat with GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=sandbox-apply-exit-71-repeat.'
            )
        else:
            reason = (f"[Guarded Auto Skills] blocked by rule {rule}. Use a reversible way (skill guarded-auto-skills:guard-blocked-command); if the operation is "
                      "really authorized, set GUARDED_AUTO_SKILLS_MODE=shadow for that session and re-check the exact target.")
        shadow = MODE == "shadow" or (rule == SANDBOX_REFUSAL_RULE and SANDBOX_REPEAT_MODE != "enforce")
        if shadow:
            _write_json({"hookSpecificOutput": {"hookEventName": kind, "additionalContext": reason}})
            _record(event, (rule,), "shadow", started_at)
        else:
            _write_json({"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                                                "permissionDecisionReason": reason}})
            _record(event, (rule,), "deny", started_at)


def main():
    started_at = time.perf_counter()
    try:
        event = json.load(sys.stdin)
        if isinstance(event, dict):
            handle(event, started_at)
    except Exception as exc:
        _diagnostic("hook_unhandled_error", error_type=type(exc).__name__, fields=_exception_fields(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
