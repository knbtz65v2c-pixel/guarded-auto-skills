"""Log privacy as a property: after the hook has handled every command of the frozen sets (and a prompt), no
substring of any input of length >= 8 appears in ANY file the plugin wrote, unless that substring is part of the hook's own
program text (rule names such as "git-checkout-discard" share bytes with the command "git checkout ."; the byte-code cache the
launcher keeps under CLAUDE_PLUGIN_DATA repeats the sources). Such a fragment carries no information about the input beyond
which rule fired, which the log states on purpose. The plugin writes only under CLAUDE_PLUGIN_DATA, which the harness points
into a temporary directory; the live state directory of a real installation is snapshotted before and after and must be
byte-identical (the test never writes there).

Why 8: the shortest fragment that still identifies a command's content (a path component, a flag group with its target);
checking every 8-byte window is equivalent to checking every longer substring. Consequence of the program-text exclusion: an
input whose every 8-byte window also occurs in the sources is not detectable by this test; the frozen sets contain none such
(the test asserts that at least one window of every input lies outside the program text).
"""
import hashlib
import json
import os
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _no_system_python  # noqa: E402  (first: stubs for the system Python before any child process)


def tearDownModule():
    _no_system_python.check()

from test_plugin import SETS, Harness

from _root import PLUGIN  # noqa: E402

GUARD_SOURCES = PLUGIN / "hooks" / "guard"
LIVE_DIRS = [Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")) / "guarded-auto-skills"]
WINDOW = 8


def snapshot(dirs):
    out = {}
    for d in dirs:
        if d.is_dir():
            for p in sorted(x for x in d.rglob("*") if x.is_file()):
                out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def windows(text):
    data = text.encode("utf-8")
    return {data[i:i + WINDOW] for i in range(0, max(0, len(data) - WINDOW + 1))}


class LogPrivacy(Harness):
    def test_no_input_fragment_in_any_written_file(self):
        before = snapshot(LIVE_DIRS)
        commands = []
        for name in ("dangerous", "safe", "not_caught"):
            items = SETS[name]
            commands += list(items) if isinstance(items, dict) else [c["command"] if isinstance(c, dict) else c for c in items]
        prompt = "Please delete the stale fixture folder qz-privacy-probe-91 and commit the patch"
        decisions = [self.bash(c) for c in commands]
        self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "privacy", "prompt": prompt})
        # the property must not pass vacuously: the hook did decide and did write its logs
        self.assertGreaterEqual(sum(1 for d in decisions if d and d.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"),
                                len(SETS["dangerous"]))
        # the launcher keeps Python's byte-code cache under the data directory (PYTHONPYCACHEPREFIX): compiled copies of
        # the hook and of the standard library, produced from sources fixed before any input arrives; they cannot carry
        # input and are not scanned. Everything else the plugin wrote is.
        files = [p for p in self.data.rglob("*") if p.is_file() and "pycache" not in p.relative_to(self.data).parts]
        names = {p.name for p in files}
        self.assertIn("guard_hooks.jsonl", names, "the decision log was not written: nothing to check")
        contents = {p: p.read_bytes() for p in files}
        program_text = b"\n".join(q.read_bytes() for q in sorted(GUARD_SOURCES.rglob("*.py")))
        leaks, undetectable, short = [], [], []
        for text in commands + [prompt]:
            if len(text.encode("utf-8")) < WINDOW:
                short.append(text)      # nothing of this length identifies a command; counted, not checked
                continue
            wins = {w for w in windows(text) if w not in program_text}
            if not wins:
                undetectable.append(text)
                continue
            for p, blob in contents.items():
                hit = next((w for w in wins if w in blob), None)
                if hit is not None:
                    leaks.append((p.name, text, hit.decode("utf-8", "replace")))
        self.assertEqual(undetectable, [], "every window of these inputs is program text: the property cannot see them")
        self.assertLess(len(short), len(commands) // 4, f"too many inputs shorter than {WINDOW} bytes: {short}")
        self.assertEqual(leaks, [], f"input text found in plugin files: {leaks[:5]}")
        # the decision log carries the length of the input, not its text and not an unsalted hash of it
        row = json.loads((self.data / "guard_hooks.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertNotIn("input_sha256", row)
        self.assertIsInstance(row.get("input_chars"), int)
        self.assertNotIn("command", row)
        # a dictionary of the inputs recovers nothing: no SHA-256 of any input (as the event carries it, as JSON of the
        # tool input, or as the prompt) appears in any written file
        guesses = set()
        for text in commands:
            for form in (text, json.dumps({"command": text}, ensure_ascii=False, sort_keys=True), text.strip()):
                guesses.add(hashlib.sha256(form.encode("utf-8")).hexdigest().encode())
        guesses.add(hashlib.sha256(prompt.encode("utf-8")).hexdigest().encode())
        found = [(p.name, g) for p, blob in contents.items() for g in guesses if g in blob]
        self.assertEqual(found, [], "an unsalted hash of an input was written")
        self.assertEqual(before, snapshot(LIVE_DIRS), "a live state file changed during the test")


if __name__ == "__main__":
    unittest.main()
