#!/usr/bin/env python3
"""guarded-auto-skills skill hints: on a prompt (UserPromptSubmit), name 0-3 skills of this plugin that fit it.

No model and no network: standard library only. Method:

* each skill gives two fields per language -- "use" (frontmatter description + the "When to use" paragraph +
  the skill name) and "avoid" (the "When not to use" paragraph and description sentences starting with
  "Do not use");
* features are character 4-grams inside words (words padded with "_"), so Russian word endings do not need a
  stemmer;
* the match of a prompt with a field is BM25 (k1 = 1.2, b = 0.75, IDF over the skills of one language);
* the score is BM25 of the "use" field divided by the prompt's own information (the score a document holding
  every prompt feature once would get), so prompts of different length are comparable;
* a skill is dropped when its "avoid" field matches the prompt at least as well as its "use" field;
* skills with score >= theta (threshold.json) are shown, best first, at most three.

Nothing about the prompt is written anywhere: no text, no hash, no length. Only an internal failure leaves one
diagnostic line (error type and function, no input) in the plugin data directory.

Off by default: only GUARDED_AUTO_SKILLS_HINTS=on switches the hints on; GUARDED_AUTO_SKILLS_MODE=off switches them off.
"""
import datetime as dt
import json
import math
import os
import re
import stat
import sys
import traceback
import unicodedata
from pathlib import Path

K1 = 1.2
B = 0.75
NGRAM = 4
MAX_HINTS = 3
MIN_PROMPT_CHARS = 12  # non-space characters, same rule as the guard's reminders
MAX_PROMPT_CHARS = 4000
PLUGIN_NAME = "guarded-auto-skills"

MARKERS = {
    "en": ("**When to use:**", "**When not to use:**"),
    "ru": ("**Когда применять:**", "**Когда не применять:**"),
}
AVOID_SENTENCE = re.compile(r"^(do not use|don't use|не применять|не использовать)\b", re.IGNORECASE)
WORD = re.compile(r"[^\W_]+", re.UNICODE)
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
LATIN = re.compile(r"[A-Za-z]")


def plugin_root(start=None):
    """The plugin folder, found by its marker file rather than by counting levels."""
    here = Path(start or __file__).resolve()
    for folder in (here, *here.parents):
        if (folder / ".claude-plugin" / "plugin.json").is_file():
            return folder
    raise FileNotFoundError(".claude-plugin/plugin.json not found above the hint module")


def language(text):
    return "ru" if len(CYRILLIC.findall(text)) > len(LATIN.findall(text)) else "en"


def normalize(text):
    return unicodedata.normalize("NFKC", text).lower().replace("ё", "е")


def features(text):
    """Character 4-grams inside words; a word shorter than 3 characters is one feature."""
    out = []
    for word in WORD.findall(normalize(text)):
        padded = "_" + word + "_"
        if len(word) < 3:
            out.append(padded)
            continue
        out.extend(padded[i:i + NGRAM] for i in range(len(padded) - NGRAM + 1))
    return out


def _paragraph(lines, marker):
    for index, line in enumerate(lines):
        if line.startswith(marker):
            parts = [line[len(marker):].strip()]
            for follow in lines[index + 1:]:
                if not follow.strip():
                    break
                parts.append(follow.strip())
            return " ".join(p for p in parts if p)
    return ""


def _description(text):
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    head = text[3:end] if end != -1 else ""
    for line in head.splitlines():
        if line.startswith("description:"):
            value = line[len("description:"):].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return ""


def skill_fields(text, lang, name):
    """(use, avoid) texts of one SKILL file."""
    use_marker, avoid_marker = MARKERS[lang]
    lines = text.splitlines()
    use, avoid = [name.replace("-", " ")], []
    for sentence in re.split(r"(?<=[.!?])\s+", _description(text)):
        (avoid if AVOID_SENTENCE.match(sentence.strip()) else use).append(sentence)
    use.append(_paragraph(lines, use_marker))
    avoid.append(_paragraph(lines, avoid_marker))
    return " ".join(u for u in use if u), " ".join(a for a in avoid if a)


def load_skills(skills_dir, lang):
    """name -> (use features, avoid features). A language file that is missing falls back to SKILL.md."""
    out = {}
    for folder in sorted(Path(skills_dir).iterdir()):
        english = folder / "SKILL.md"
        if not english.is_file():
            continue
        source, marker_lang = english, "en"
        if lang == "ru" and (folder / "SKILL.ru.md").is_file():
            source, marker_lang = folder / "SKILL.ru.md", "ru"
        use, avoid = skill_fields(source.read_text(encoding="utf-8"), marker_lang, folder.name)
        out[folder.name] = (features(use), features(avoid))
    if not out:
        raise FileNotFoundError("no skills found")
    return out


class Index:
    def __init__(self, skills):
        self.names = sorted(skills)
        self.n = len(self.names)
        df = {}
        self.tf = {}
        self.length = {}
        for name in self.names:
            use, avoid = skills[name]
            for t in set(use) | set(avoid):
                df[t] = df.get(t, 0) + 1
            for field, feats in (("use", use), ("avoid", avoid)):
                counts = {}
                for t in feats:
                    counts[t] = counts.get(t, 0) + 1
                self.tf[(name, field)] = counts
                self.length[(name, field)] = len(feats)
        self.idf = {t: math.log(1 + (self.n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self.idf_unseen = math.log(1 + (self.n + 0.5) / 0.5)
        self.avgdl = {}
        for field in ("use", "avoid"):
            total = sum(self.length[(name, field)] for name in self.names)
            self.avgdl[field] = (total / self.n) or 1.0

    def bm25(self, terms, name, field):
        counts = self.tf[(name, field)]
        norm = K1 * (1 - B + B * self.length[(name, field)] / self.avgdl[field])
        score = 0.0
        for t in terms:
            f = counts.get(t)
            if f:
                score += self.idf[t] * f * (K1 + 1) / (f + norm)
        return score

    def self_information(self, terms):
        return sum(self.idf.get(t, self.idf_unseen) * (K1 + 1) for t in terms)


def rank(prompt, skills_dir=None):
    """(language, [(name, score, use_bm25, avoid_bm25)] for every skill, best first)."""
    text = prompt[:MAX_PROMPT_CHARS]
    lang = language(text)
    index = Index(load_skills(skills_dir or plugin_root() / "skills", lang))
    terms = set(features(text))
    total = index.self_information(terms)
    rows = []
    for name in index.names:
        use = index.bm25(terms, name, "use")
        avoid = index.bm25(terms, name, "avoid")
        rows.append((name, use / total if total > 0 else 0.0, use, avoid))
    rows.sort(key=lambda row: (-row[1], row[0]))
    return lang, rows


def select(rows, theta):
    """Skills to show: score >= theta, not vetoed by "When not to use", at most three."""
    chosen = [name for name, score, use, avoid in rows if score >= theta and avoid < use]
    return chosen[:MAX_HINTS]


def load_theta(folder=None):
    data = json.loads((Path(folder or Path(__file__).resolve().parent) / "threshold.json").read_text(encoding="utf-8"))
    theta = float(data["theta"])
    if not (0.0 <= theta <= 1.0 or theta == math.inf):
        raise ValueError("theta out of range")
    return theta


def suggest(prompt, theta=None, skills_dir=None):
    if len("".join(prompt.split())) < MIN_PROMPT_CHARS:
        return []
    _, rows = rank(prompt, skills_dir)
    return select(rows, load_theta() if theta is None else theta)


def _enabled():
    """Off unless GUARDED_AUTO_SKILLS_HINTS is exactly "on" in any letter case (the launcher checks this first)."""
    return (os.environ.get("GUARDED_AUTO_SKILLS_HINTS", "").lower() == "on"
            and os.environ.get("GUARDED_AUTO_SKILLS_MODE", "enforce").strip().lower() != "off")


def _data_dir():
    explicit = os.environ.get("CLAUDE_PLUGIN_DATA")
    if explicit:
        return Path(explicit)
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(state) / PLUGIN_NAME


def _diagnostic(exc):
    """One line without input: time, error type, failing function of this module."""
    try:
        frames = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name == Path(__file__).name]
        row = {"at": dt.datetime.now(dt.timezone.utc).isoformat(), "kind": "skill_hint_error",
               "error_type": type(exc).__name__, "where": frames[-1].name if frames else "unknown"}
        folder = _data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        # O_NOFOLLOW is atomic with the open: an is_symlink() check before open would race.
        # Never fall back to a link-following write on a platform without this flag.
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(folder / "skill_hint_diagnostics.jsonl", flags, 0o600)
        try:
            info = os.fstat(fd)
            # Only an ordinary, unaliased log is acceptable. Nonblocking open also avoids
            # waiting for a reader if the path was replaced by a named pipe.
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return
            payload = (json.dumps(row, sort_keys=True) + "\n").encode("utf-8")
            if os.write(fd, payload) != len(payload):
                raise OSError("short hint diagnostic write")
        finally:
            os.close(fd)
    except Exception:  # noqa: BLE001  (a diagnostic must not break the hook)
        pass


def handle(event):
    if not _enabled() or event.get("hook_event_name") != "UserPromptSubmit":
        return
    names = suggest(str(event.get("prompt", "")))
    if not names:
        return
    context = ("Skills that may fit this prompt (keyword match against each skill's \"When to use\", no model; "
               "open one only if it really applies): " + ", ".join(PLUGIN_NAME + ":" + n for n in names) + ".")
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                        "additionalContext": context}}, ensure_ascii=False))


def main():
    try:
        event = json.load(sys.stdin)
        if isinstance(event, dict):
            handle(event)
    except Exception as exc:  # noqa: BLE001  (fail-open; the failure stays visible in the diagnostic file)
        _diagnostic(exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
