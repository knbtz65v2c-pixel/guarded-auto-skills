#!/bin/sh
# guarded-auto-skills hook launcher. Claude Code runs it for SessionStart, PreToolUse(Bash), PostToolUse(Bash),
# PostToolUseFailure(Bash) and UserPromptSubmit (hooks/hooks.json); the hook event arrives on stdin and the decision
# leaves on stdout.
#
# Interpreter, first one that WORKS wins:
#   1) $GUARDED_AUTO_SKILLS_PYTHON;
#   2) first line of $DATA/hook_python (the pin): a bare NAME, python3.N or python3, looked up on PATH; any other
#      line (also an absolute path written by an earlier version) counts as no pin;
#   3) the newest python3.N (N >= 11) on PATH that runs and reports Python >= 3.11, else python3 if it does;
#      the NAME of the choice is written to $DATA/hook_python - never its path (no absolute path in the data
#      directory).
# "Works" is checked by the result of running it, not by its exit code: a candidate must compute a one-time
# proof before it is pinned, and every hook run must return an acknowledgement with that proof plus an answer in
# the hook protocol. A pinned or explicit interpreter that fails this is recorded, dropped and replaced within
# the same call.
#
# Every interpreter run uses -I (isolated mode: PYTHON* variables and the user site are ignored and neither
# the script's directory nor the current directory is put on sys.path; on 3.11+ -I also implies -P). The hook
# is started through a small loader that appends hooks/guard to the END of sys.path, so a stray file such as
# hooks/guard/json.py cannot shadow a standard-library module. No bytecode is written (-B): a bytecode cache
# under the data directory would repeat the absolute path of the plugin, which holds the user name.
#
# Fail-open but never silent: if no working interpreter exists, every call prints a systemMessage for the user
# and appends a line to $DATA/launcher_failures.jsonl (time, kind, source, exit code; no paths, no input).
# State and logs go to $CLAUDE_PLUGIN_DATA, never into the plugin directory. The launcher always exits 0.
#
# A log or state file that cannot be written (data directory missing and not creatable, read-only, denied by a
# sandbox, a link) never changes the decision and is never silent: the call's single systemMessage says that
# logging is off, with the error code(s) and the data directory. The launcher notes its own failed writes (the pin,
# launcher_failures.jsonl, diagnostics); the loader notes every failed open-for-write or mkdir under the data
# directory made while the hook runs and reports the codes in its acknowledgement. The shell's own error text for
# a failed redirection is never printed raw.
#
# First argument: "hint" runs the skill-hint hook (hooks/hint/skill_hint.py, UserPromptSubmit) through the same
# interpreter choice; "post" runs the guard for a Bash result (see below); "skills" prints the skill list (see below);
# "report" runs the detection report (report/guarded_auto_skills_report.py) with the same interpreter choice and
# passes on its arguments and exit code (see below); anything else, or none, runs the guard. A hint failure is reported as "skill hints are off",
# not as the guard being down (the guard reports itself from its own call).
umask 077
# GUARDED_AUTO_SKILLS_MODE=off (any letter case, spaces around ignored): every hook of the plugin does nothing. The
# call ends here, before any Python is started and before the data directory is created or written.
trim() {
  trimmed=$1
  while :; do case $trimmed in [[:space:]]*) trimmed=${trimmed#?} ;; *[[:space:]]) trimmed=${trimmed%?} ;; *) break ;; esac; done
}
trim "${GUARDED_AUTO_SKILLS_MODE:-}"; mode=$trimmed
trim "${GUARDED_AUTO_SKILLS_SKILL_LIST:-}"; skill_list=$trimmed
if [ "${1:-}" != report ]; then
  case $mode in [Oo][Ff][Ff]) cat > /dev/null; exit 0 ;; esac
fi
# Skill hints are OFF by default (see README, Skill hints). Unless GUARDED_AUTO_SKILLS_HINTS is
# exactly "on" (any letter case) the hint call ends here: no Python is started and nothing is created or written.
if [ "${1:-}" = hint ]; then
  case ${GUARDED_AUTO_SKILLS_HINTS:-} in [Oo][Nn]) ;; *) cat > /dev/null; exit 0 ;; esac
fi
# "post" (PostToolUse / PostToolUseFailure on Bash): only a sandbox refusal is of interest; an event without the text
# "sandbox_apply" (any letter case) ends here without starting Python, so ordinary Bash results cost no interpreter.
if [ "${1:-}" = post ]; then
  event=$(cat)
  case $event in *[Ss][Aa][Nn][Dd][Bb][Oo][Xx]_[Aa][Pp][Pp][Ll][Yy]*) ;; *) exit 0 ;; esac
fi
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
# "skills" (SessionStart): print the list of shipped skills (hooks/skills-list.txt: one line per skill, its name and
# the sentence of its description that says when to use it) as plain text, which Claude Code adds to the session's
# context. No Python is started and nothing is created or written. Off with GUARDED_AUTO_SKILLS_MODE=off or GUARDED_AUTO_SKILLS_SKILL_LIST=off (any letter case, spaces
# around ignored, as for the mode).
if [ "${1:-}" = skills ]; then
  cat > /dev/null
  case $skill_list in [Oo][Ff][Ff]) exit 0 ;; esac
  cat "$here/skills-list.txt" 2>/dev/null
  exit 0
fi
root=$(CDPATH= cd -- "$here/.." 2>/dev/null && pwd -P) || root=
data=${CLAUDE_PLUGIN_DATA:-${XDG_STATE_HOME:-$HOME/.local/state}/guarded-auto-skills}
[ -d "$data" ] || mkdir -p "$data" 2>/dev/null
case ${1:-} in
  hint) folder=$root/hooks/hint; hook=$folder/skill_hint.py ;;
  *) folder=$root/hooks/guard; hook=$folder/guard_hook.py ;;
esac
case ${1:-} in post|report) ;; *) event=$(cat) ;; esac  # buffered: the event may go to a second interpreter

# The plugin owns its log paths: inherited GUARDED_AUTO_SKILLS_* log variables are overridden on purpose.
GUARDED_AUTO_SKILLS_HOOK_LOG=$data/guard_hooks.jsonl
GUARDED_AUTO_SKILLS_OBSERVATION_LOG=$data/guard_observations.jsonl
GUARDED_AUTO_SKILLS_DIAGNOSTIC_LOG=$data/guard_diagnostics.jsonl
GUARDED_AUTO_SKILLS_REFUSAL_LEDGER=$data/guard_refusals.jsonl
GUARDED_AUTO_SKILLS_MODE=${GUARDED_AUTO_SKILLS_MODE:-enforce}
GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=${GUARDED_AUTO_SKILLS_DISABLED_CONTROLS:-}
export GUARDED_AUTO_SKILLS_HOOK_LOG GUARDED_AUTO_SKILLS_OBSERVATION_LOG GUARDED_AUTO_SKILLS_DIAGNOSTIC_LOG GUARDED_AUTO_SKILLS_REFUSAL_LEDGER \
  GUARDED_AUTO_SKILLS_MODE GUARDED_AUTO_SKILLS_DISABLED_CONTROLS
# Catalogs always come from the plugin itself, and the HMAC key always lives in the data directory.
unset GUARDED_AUTO_SKILLS_CONTROLS GUARDED_AUTO_SKILLS_SANDBOX_REPEAT_MODE GUARDED_AUTO_SKILLS_INSTALL_KEY

log_codes=  # error codes of failed writes in the data directory during this call (comma-separated, unique)
add_code() {
  case ",$log_codes," in *",$1,"*) ;; *) log_codes=${log_codes:+$log_codes,}$1 ;; esac
}
code_of() {  # the shell's or a tool's error text -> an errno name; the text itself is never printed
  case $1 in
    *"Operation not permitted"*) add_code EPERM ;;
    *"Permission denied"*) add_code EACCES ;;
    *"No such file or directory"*) add_code ENOENT ;;
    *"Read-only file system"*) add_code EROFS ;;
    *"No space left"*) add_code ENOSPC ;;
    *"Too many levels of symbolic links"*) add_code ELOOP ;;
    *"cannot overwrite existing file"*|*"File exists"*) add_code EEXIST ;;
    *"Not a directory"*) add_code ENOTDIR ;;
    *"Is a directory"*) add_code EISDIR ;;
    *) add_code EIO ;;
  esac
}
json_text() {  # a value for a JSON string written with printf: control characters dropped, \ and " escaped;
  # shell only (PATH may hold no tr or sed)
  case $1 in
    *[\\\"[:cntrl:]]*) ;;
    *) printf '%s' "$1"; return 0 ;;
  esac
  rest=$1 res=
  while [ -n "$rest" ]; do
    c=${rest%"${rest#?}"}
    rest=${rest#?}
    case $c in
      \\) res="$res\\\\" ;;
      \") res="$res\\\"" ;;
      [[:cntrl:]]) ;;
      *) res="$res$c" ;;
    esac
  done
  printf '%s' "$res"
}

note_link() {  # kind; a diagnostic without a path, never written through a link
  [ -L "$data/guard_diagnostics.jsonl" ] && { add_code ELOOP; return 0; }
  werr=$( { printf '{"at": "%s", "kind": "%s", "source": "run_guard", "fail_mode": "open"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null)" "$1" >> "$data/guard_diagnostics.jsonl"; } 2>&1 ) || code_of "$werr"
}

record() {  # kind source exit-code; never written through a link: a link is noted, not followed
  if [ -L "$data/launcher_failures.jsonl" ]; then
    add_code ELOOP
    note_link launcher_log_is_link
    return 0
  fi
  werr=$( { printf '{"at": "%s", "hook": "%s", "kind": "%s", "source": "%s", "exit_code": %s}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null)" "${hook##*/}" "$1" "$2" "${3:-null}" \
    >> "$data/launcher_failures.jsonl"; } 2>&1 ) || code_of "$werr"
}

# Liveness is judged by the RESULT, never by the exit code alone (an executable that exits 0 and does nothing,
# e.g. /usr/bin/true or a stub named python3.13, must not count). Each launcher run draws a one-time number;
# the probe and the loader must return number * 7919 mod 1000003, which only real Python arithmetic produces.
nonce=$(( ($$ * 131 + $(date +%s 2>/dev/null || echo 7)) % 900000 + 100000 ))
proof=$(( nonce * 7919 % 1000003 ))
NL='
'

# On macOS /usr/bin/python3 is a stub that, when the command line developer tools are not installed, opens a dialog
# asking to install them instead of running Python; it is never started then (xcode-select -p fails without them).
# Elsewhere there is no /usr/bin/xcode-select and /usr/bin/python3 is an ordinary interpreter.
# The comparison is made on resolved paths: a bare name is looked up on PATH, links are followed and the folder is
# taken with cd -P, so /usr//bin/python3, /usr/bin/../bin/python3 or a link named python3.13 to it are the stub too.
canon() {  # path -> the same file with its links and its folder resolved (shell only; readlink only if present)
  f=$1 n=0
  case $f in */*) ;; *) f=$(command -v -- "$f" 2>/dev/null) || f=$1 ;; esac
  while [ -L "$f" ] && [ "$n" -lt 40 ]; do
    l=$(/usr/bin/readlink "$f" 2>/dev/null) || break
    case $l in /*) f=$l ;; *) f=${f%/*}/$l ;; esac
    n=$((n + 1))
  done
  case $f in */*) d=$(CDPATH= cd -P -- "${f%/*}/" 2>/dev/null && pwd -P) || d= ;; *) d= ;; esac
  if [ -n "$d" ]; then printf '%s/%s' "${d%/}" "${f##*/}"; else printf '%s' "$f"; fi
}
mac_stub() {
  [ -x /usr/bin/xcode-select ] && [ "$(canon "$1")" = "$(canon /usr/bin/python3)" ] && \
    ! /usr/bin/xcode-select -p > /dev/null 2>&1
}

works() {  # interpreter -> success if it computes the proof and reports Python >= 3.11
  [ -n "$1" ] || return 1
  mac_stub "$1" && return 1
  answer=$("$1" -I -c 'import sys; print(int(sys.argv[1]) * 7919 % 1000003, int(sys.version_info >= (3, 11)))' \
    "$nonce" < /dev/null 2>/dev/null) || return 1
  [ "$answer" = "$proof 1" ]
}

# The loader loads the hook as a module by its file path (its own "__main__" block does not run; nothing on sys.path
# can replace it; its bytecode is cached like any imported module's), calls its main() itself with
# stdout captured, and acknowledges "ok" only if main() was really called, returned 0 and the answer is the hook
# protocol (empty, or one JSON object). An empty answer is the hook's normal "allow", so whether the hook ran is
# decided by the call, not by the output. The acknowledgement line (proof + ok/bad) precedes the answer.
loader='import builtins, errno, io, json, importlib.util, os, pathlib, sys
nonce, folder, script, data = sys.argv[1:5]
sys.path.append(folder)
real, buffer, code, called = sys.stdout, io.StringIO(), 1, False
sys.stdout, sys.argv = buffer, [script]
failed, base, fds = set(), os.path.abspath(data), {}
def inside(path):
    try:
        path = os.path.abspath(os.fspath(path))
    except Exception:
        return False
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)
def note(exc, path):
    if inside(path):
        failed.add(errno.errorcode.get(getattr(exc, "errno", None) or 0, type(exc).__name__))
def short(path):
    if inside(path):
        failed.add("SHORT_WRITE")
originals = os.open, io.open, builtins.open, pathlib.Path.mkdir, os.write, os.fsync, os.close
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND
def os_open(path, flags, *args, **kwargs):
    try:
        fd = originals[0](path, flags, *args, **kwargs)
    except OSError as exc:
        if flags & WRITING:
            note(exc, path)
        raise
    if flags & WRITING and inside(path):
        fds[fd] = path
    return fd
def os_write(fd, data):
    try:
        count = originals[4](fd, data)
    except OSError as exc:
        if fd in fds:
            note(exc, fds[fd])
        raise
    if fd in fds and count < len(data):
        short(fds[fd])
    return count
def os_fsync(fd):
    number = fd if isinstance(fd, int) else fd.fileno()
    try:
        return originals[5](fd)
    except OSError as exc:
        if number in fds:
            note(exc, fds[number])
        raise
def os_close(fd):
    path = fds.pop(fd, None)
    try:
        return originals[6](fd)
    except OSError as exc:
        if path is not None:
            note(exc, path)
        raise
class Watched:
    def __init__(self, f, path):
        object.__setattr__(self, "_f", f)
        object.__setattr__(self, "_p", path)
    def __getattr__(self, name):
        return getattr(self._f, name)
    def __setattr__(self, name, value):
        setattr(self._f, name, value)
    def __iter__(self):
        return iter(self._f)
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        self.close()
    def _call(self, name, *args):
        try:
            return getattr(self._f, name)(*args)
        except OSError as exc:
            note(exc, self._p)
            raise
    def write(self, data):
        count = self._call("write", data)
        if isinstance(count, int) and count < len(data):
            short(self._p)
        return count
    def writelines(self, lines):
        return self._call("writelines", lines)
    def flush(self):
        return self._call("flush")
    def close(self):
        try:
            number = self._f.fileno()
        except (OSError, ValueError):
            number = None
        try:
            return self._call("close")
        finally:
            fds.pop(number, None)
def wrap_open(index):
    def opener(file, mode="r", *args, **kwargs):
        writing = any(c in str(mode) for c in "wax+")
        target = fds.get(file) if isinstance(file, int) else file
        try:
            f = originals[index](file, mode, *args, **kwargs)
        except OSError as exc:
            if writing:
                note(exc, target)
            raise
        if not (writing and inside(target)):
            return f
        try:
            fds[f.fileno()] = target
        except (OSError, ValueError):
            pass
        return Watched(f, target)
    return opener
def mkdir(self, *args, **kwargs):
    try:
        return originals[3](self, *args, **kwargs)
    except OSError as exc:
        note(exc, self)
        raise
watchers = os_open, wrap_open(1), wrap_open(2), mkdir, os_write, os_fsync, os_close
os.open, io.open, builtins.open, pathlib.Path.mkdir, os.write, os.fsync, os.close = watchers
try:
    spec = importlib.util.spec_from_file_location("guarded_auto_skills_hook", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # a source loader; -B: no bytecode is written
    hook = vars(module)
    if callable(hook.get("main")) and callable(hook.get("handle")):
        code, called = hook["main"](), True
except SystemExit as stop:
    code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
finally:
    sys.stdout = real
    os.open, io.open, builtins.open, pathlib.Path.mkdir, os.write, os.fsync, os.close = originals
text = buffer.getvalue()
try:
    good = called and code == 0 and (not text.strip() or isinstance(json.loads(text), dict))
except ValueError:
    good = False
real.write("GUARDED-AUTO-SKILLS-ACK %d %s %s\n" % (int(nonce) * 7919 % 1000003, "ok" if good else "bad",
                                                    ",".join(sorted(failed)) or "-"))
real.write(text)'

choose() {  # print the first working candidate
  n=40
  while [ "$n" -ge 11 ]; do
    candidate=$(command -v "python3.$n" 2>/dev/null) || candidate=
    if works "$candidate"; then printf '%s' "$candidate"; return 0; fi
    n=$((n - 1))
  done
  candidate=$(command -v python3 2>/dev/null) || candidate=
  if works "$candidate"; then printf '%s' "$candidate"; return 0; fi
  return 1
}

# "report" (the detection-report skill): the same choice as for the hooks - GUARDED_AUTO_SKILLS_PYTHON if it works,
# else the pin, else the newest working python3.N (N >= 11) - so the macOS python3 stub is never started. The
# report's own arguments and exit code are passed on; stdin is not read. Without a working Python 3.11+ the call
# prints one line saying so and exits 1.
if [ "${1:-}" = report ]; then
  shift
  py=
  if works "${GUARDED_AUTO_SKILLS_PYTHON:-}"; then
    py=$GUARDED_AUTO_SKILLS_PYTHON
  else
    pin_name=
    [ -r "$data/hook_python" ] && { IFS= read -r pin_name < "$data/hook_python" || true; }
    case $pin_name in
      python3|python3.[0-9]|python3.[0-9][0-9]) pinned=$(command -v "$pin_name" 2>/dev/null) && works "$pinned" && py=$pinned ;;
    esac
    [ -n "$py" ] || py=$(choose) || py=
  fi
  if [ -z "$py" ]; then
    printf '%s\n' "guarded-auto-skills report: no working Python 3.11 or newer was found. Install Python 3.11 or newer on PATH, or set GUARDED_AUTO_SKILLS_PYTHON=/path/to/python3."
    exit 1
  fi
  exec "$py" -I -B "$root/report/guarded_auto_skills_report.py" "$@"
fi

run_hook() {  # interpreter; success only with a valid acknowledgement; sets $out (the answer) and $why
  if mac_stub "$1"; then
    rc=127 why="the macOS python3 stub without the command line developer tools"
    return 1
  fi
  raw=$(printf '%s' "$event" | "$1" -I -S -B -c "$loader" "$nonce" "$folder" "$hook" "$data" 2>/dev/null)
  rc=$?
  expected="GUARDED-AUTO-SKILLS-ACK $proof ok "
  first=${raw%%"$NL"*}
  case $first in
    "$expected"*)
      codes=${first#"$expected"}
      case $codes in
        -|[A-Z]*)
          case $codes in *[!A-Za-z0-9_,-]*) ;; *)
            case $raw in *"$NL"*) out=${raw#*"$NL"} ;; *) out= ;; esac
            [ "$codes" = - ] || { IFS=,; for c in $codes; do add_code "$c"; done; unset IFS; }
            return 0 ;;
          esac ;;
      esac ;;
  esac
  out=
  if [ "$rc" -ne 0 ]; then why="exit $rc"
  elif [ -z "$raw" ]; then why="no answer"
  else why="no valid answer"
  fi
  return 1
}

log_off() {  # the one sentence about logs that could not be written in this call (empty if none)
  [ -n "$log_codes" ] || return 0
  codes_text=
  IFS=,
  for c in $log_codes; do codes_text="${codes_text:+$codes_text, }$c"; done
  unset IFS
  if [ "${1:-}" = unprotected ]; then
    printf '%s' "Its logs in $data cannot be written either ($codes_text)."
  elif [ "${hook##*/}" = skill_hint.py ]; then
    printf '%s' "Guarded Auto Skills: cannot write its logs in $data ($codes_text); skill hints still work, logging is off."
  else
    printf '%s' "Guarded Auto Skills: cannot write its logs in $data ($codes_text); protection is still active, logging is off."
  fi
}

merge_shell() {  # $out (one JSON object or blank, checked by the loader) without a "systemMessage" key: print it with the
  # notice as its first key - no interpreter, so nothing here can fail; returns 1 if $out has that key already
  case $out in *'"systemMessage"'*) return 1 ;; esac
  body=$out
  while :; do case $body in [[:space:]]*) body=${body#?} ;; *) break ;; esac; done
  if [ -z "$body" ]; then printf '{"systemMessage": "%s"}\n' "$(json_text "$notice")"; return 0; fi  # blank answer
  case $body in "{"*) ;; *) return 1 ;; esac
  body=${body#?}
  rest=$body
  while :; do case $rest in [[:space:]]*) rest=${rest#?} ;; *) break ;; esac; done
  case $rest in
    "}"*) printf '{"systemMessage": "%s"%s\n' "$(json_text "$notice")" "$rest" ;;
    *) printf '{"systemMessage": "%s", %s\n' "$(json_text "$notice")" "$body" ;;
  esac
}

emit() {  # print the hook output with $notice added as a systemMessage (the decision itself is kept)
  lost=$(log_off)
  notice="${notice:+$notice${lost:+ }}$lost"
  if [ -z "$notice" ]; then
    printf '%s' "$out"
  elif [ -z "$out" ]; then
    printf '{"systemMessage": "%s"}\n' "$(json_text "$notice")"
  elif ! merge_shell; then
    # the answer has its own systemMessage (the shipped hooks never write one): join both in Python; if that fails,
    # the answer goes out unchanged (stdout holds one JSON object, so a second object is not an option) and the
    # failure is recorded
    merged=$(printf '%s' "$out" | "$1" -I -c 'import json, sys
d = json.loads(sys.stdin.read())
d["systemMessage"] = (str(d.get("systemMessage", "")) + " " + sys.argv[1]).strip()
print(json.dumps(d, ensure_ascii=False))' "$notice" 2>/dev/null) && [ -n "$merged" ] && { printf '%s\n' "$merged"; exit 0; }
    record emit_merge_failed launcher
    printf '%s' "$out"
  fi
  exit 0
}

unprotected() {  # kind
  record "$1" none
  lost=$(log_off unprotected)
  notice="${notice:+$notice${lost:+ }}$lost"
  if [ "${hook##*/}" = skill_hint.py ]; then
    printf '{"systemMessage": "%s"}\n' "$(json_text "guarded-auto-skills skill hints are off: $2${notice:+ $notice}")"
    exit 0
  fi
  printf '{"systemMessage": "%s"}\n' "$(json_text "guarded-auto-skills is NOT protecting this session: $2 Destructive-command blocking \
and prompt reminders are off until this is fixed. Install Python 3.11 or newer on PATH, or set \
GUARDED_AUTO_SKILLS_PYTHON=/path/to/python3, then start a new session.${notice:+ $notice}")"
  exit 0
}

notice=
if [ ! -f "$hook" ]; then
  unprotected plugin_files_missing "the plugin files are incomplete (hooks/${folder##*/hooks/} is missing); reinstall the plugin."
fi

if [ -n "${GUARDED_AUTO_SKILLS_PYTHON:-}" ]; then
  if works "$GUARDED_AUTO_SKILLS_PYTHON"; then
    run_hook "$GUARDED_AUTO_SKILLS_PYTHON" && emit "$GUARDED_AUTO_SKILLS_PYTHON"
  else
    rc=1 why="not a working Python 3.11 or newer"
  fi
  record explicit_failed explicit "$rc"
  notice="guarded-auto-skills: GUARDED_AUTO_SKILLS_PYTHON does not work ($why); an automatically chosen Python was used. Fix or unset GUARDED_AUTO_SKILLS_PYTHON."
fi

pinned=
pin_name=
if [ -r "$data/hook_python" ]; then
  IFS= read -r pin_name < "$data/hook_python" || true
fi
case $pin_name in
  python3|python3.[0-9]|python3.[0-9][0-9]) pinned=$(command -v "$pin_name" 2>/dev/null) || pinned= ;;
esac
pin_broke=
if [ -n "$pinned" ] && [ -f "$pinned" ] && [ -x "$pinned" ]; then
  run_hook "$pinned" && emit "$pinned"
  record pin_failed pin "$rc"
  pin_broke="guarded-auto-skills: the pinned Python stopped working ($why)"
fi
rm -f "$data/hook_python" 2>/dev/null

if py=$(choose); then
  # noclobber: the temporary name is created new (O_EXCL); a file or link already there - even a dangling one -
  # makes the write fail instead of being followed, and the pin is simply not updated this time. The write runs in
  # this shell (a fault while writing hits the launcher itself); the shell's error text for a failed redirection
  # goes to /dev/null, and only then a second attempt to create the name in a subshell captures the text, of
  # which only the errno name is kept
  set -C
  if { printf '%s\n' "${py##*/}" > "$data/hook_python.$$"; } 2>/dev/null; then
    werr=$(mv -f "$data/hook_python.$$" "$data/hook_python" 2>&1) || code_of "$werr"
  else
    werr=$( { : > "$data/hook_python.$$"; } 2>&1 )
    code_of "$werr"
  fi
  set +C
  rm -f "$data/hook_python.$$" 2>/dev/null
  if [ -n "$pin_broke" ]; then
    if [ "$(cat "$data/hook_python" 2>/dev/null)" = "${py##*/}" ]; then
      pin_broke="$pin_broke and was replaced by a newly chosen one."
    else
      pin_broke="$pin_broke; a newly chosen one was used, but the pin could not be updated (the data directory is not writable), so this repeats on every call."
    fi
    notice="${notice:+$notice }$pin_broke"
  fi
  run_hook "$py" && emit "$py"
  record chosen_failed auto "$rc"
  rm -f "$data/hook_python" 2>/dev/null
  unprotected chosen_failed_to_run "Python was found but the guard did not work ($why)."
fi
notice="${notice:+$notice }${pin_broke:+$pin_broke.}"
unprotected no_working_python "no working Python 3.11 or newer was found."
