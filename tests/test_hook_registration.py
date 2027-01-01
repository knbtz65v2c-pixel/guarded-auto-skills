"""Manifest-driven smoke tests for documented POSIX shell-form hooks.

These tests use only fixed launcher commands and benign JSON. They do not start
Claude, install a plugin, run a model, or execute the command text in an event.
"""

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _no_system_python  # noqa: E402
from _root import PLUGIN  # noqa: E402


def tearDownModule():
    _no_system_python.check()


ROUTES = {
    "SessionStart": (("", "session"), ("skills", "skills")),
    "PreToolUse": (("", "silent"),),
    "PostToolUse": (("post", "silent"),),
    "PostToolUseFailure": (("post", "silent"),),
    "UserPromptSubmit": (("", "silent"), ("hint", "hint")),
}
def expected_hook_command(event, mode):
    # One literal path under ${CLAUDE_PLUGIN_ROOT}, in double quotes, run by /bin/sh: the
    # directory validator can follow it, and the event JSON on stdin reaches only the launcher.
    return '/bin/sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh"' + (" " + mode if mode else "")


def assert_hook_contract(case, spec):
    expected = {}
    for event, routes in ROUTES.items():
        group = {"hooks": [
            dict({"type": "command", "command": expected_hook_command(event, mode), "timeout": 10},
                 # a PreToolUse hook that fails to start (no launcher) blocks the Bash call
                 **({"onFailure": "block"} if event == "PreToolUse" else {}))
            for mode, _ in routes
        ]}
        if event in {"PreToolUse", "PostToolUse", "PostToolUseFailure"}:
            group["matcher"] = "Bash"
        expected[event] = [group]
    case.assertIsInstance(spec, dict)
    case.assertEqual(spec.get("hooks"), expected)


class HookRegistration(unittest.TestCase):
    def spec(self):
        return json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))

    def event(self, event_name, mode, base):
        fields = {"session_id": "registration-smoke", "cwd": str(base),
                  "hook_event_name": event_name, "permission_mode": "default"}
        if event_name == "SessionStart":
            fields["source"] = "startup"
        elif event_name in {"PreToolUse", "PostToolUse", "PostToolUseFailure"}:
            fields["tool_name"] = "Bash"
            fields["tool_input"] = {"command": "printf hello", "description": "Benign text"}
            if event_name == "PostToolUse":
                fields["tool_response"] = "hello"
            elif event_name == "PostToolUseFailure":
                fields["error"] = "Ordinary test error"
        elif event_name == "UserPromptSubmit":
            fields["prompt"] = ("The events.parquet file that our ingestion daemon appends to "
                                "every 5 minutes has a gap for March 3–5. I have a backfill CSV "
                                "— patch those rows into the file without breaking the running "
                                "daemon or the derived columns.") if mode == "hint" else "hi"
        return json.dumps(fields, ensure_ascii=False)

    def run_registered(self, command, event_name, mode, base, env, stdin=None):
        # Claude Code's POSIX shell form passes the fixed command string to
        # sh -c and exports the root. Emulate that documented contract locally.
        try:
            return subprocess.run(["/bin/sh", "-c", command], shell=False,
                                  input=self.event(event_name, mode, base) if stdin is None else stdin, text=True,
                                  capture_output=True, cwd=base, env=env, timeout=60)
        except subprocess.TimeoutExpired:
            self.fail(f"registered {event_name}/{mode} did not return within 60 seconds")
        except OSError as exc:
            self.fail(f"registered {event_name}/{mode} could not launch: {exc}")

    def environment(self, base):
        home = base / "home"
        home.mkdir(exist_ok=True)
        return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home),
                "GUARDED_AUTO_SKILLS_PYTHON": sys.executable, "GUARDED_AUTO_SKILLS_HINTS": "on"}

    def test_registered_handlers_dispatch_benign_json(self):
        # The root deliberately includes literal spaces, quotes, dollar,
        # backtick and backslash, with no command or executable payload.
        with tempfile.TemporaryDirectory(prefix="gas-registration-") as directory:
            base = Path(directory)
            plugin = base / ("Plugin with space and ' single " + chr(34) + " double "
                             + "$ dollar " + chr(96) + " tick " + chr(92) + " slash")
            shutil.copytree(PLUGIN, plugin)
            spec = json.loads((plugin / "hooks" / "hooks.json").read_text(encoding="utf-8"))
            assert_hook_contract(self, spec)  # rejects malformed registrations before spawning
            count = 0
            for event_name, routes in ROUTES.items():
                for index, (_, mode) in enumerate(routes):
                    with self.subTest(event=event_name, mode=mode):
                        count += 1
                        data = base / ("data-" + str(count))
                        env = self.environment(base)
                        env.update({"CLAUDE_PLUGIN_ROOT": str(plugin), "CLAUDE_PLUGIN_DATA": str(data)})
                        command = spec["hooks"][event_name][0]["hooks"][index]["command"]
                        result = self.run_registered(command, event_name, mode, base, env)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stderr, "")
                        if mode == "skills":
                            self.assertEqual(result.stdout, (plugin / "hooks" / "skills-list.txt").read_text())
                        elif mode in {"session", "hint"}:
                            self.assertTrue(result.stdout.strip(), "registered hook returned no JSON")
                            try:
                                answer = json.loads(result.stdout)
                            except json.JSONDecodeError as exc:
                                self.fail(f"registered hook returned malformed JSON: {exc}")
                            self.assertIsInstance(answer, dict)
                            self.assertNotIn("systemMessage", answer, result.stdout)
                            specific = answer.get("hookSpecificOutput")
                            self.assertIsInstance(specific, dict)
                            self.assertEqual(specific.get("hookEventName"), event_name)
                            phrase = ("Guarded Auto Skills is on in this session" if mode == "session"
                                      else "guarded-auto-skills:live-archive-repair")
                            context = specific.get("additionalContext")
                            self.assertIsInstance(context, str)
                            self.assertIn(phrase, context)
                        else:
                            self.assertEqual(result.stdout, "")
            self.assertEqual(count, 7)

    def test_missing_invalid_root_never_starts_bare_shell_on_stdin(self):
        # Without a launcher the command fails before any JSON is read as shell text; the
        # PreToolUse hook then blocks through "onFailure": "block" (checked by the contract).
        spec = self.spec()
        assert_hook_contract(self, spec)
        with tempfile.TemporaryDirectory(prefix="gas-registration-invalid-") as directory:
            base = Path(directory)
            marker = base / "stdin-ran-as-shell"
            for root in (None, "", "relative", str(base / "missing-launcher")):
                for event_name, routes in ROUTES.items():
                    for index, (_, mode) in enumerate(routes):
                        with self.subTest(root=root, event=event_name, mode=mode):
                            env = self.environment(base)
                            data = base / "unused-data"
                            env["CLAUDE_PLUGIN_DATA"] = str(data)
                            if root is not None:
                                env["CLAUDE_PLUGIN_ROOT"] = root
                            command = spec["hooks"][event_name][0]["hooks"][index]["command"]
                            result = self.run_registered(command, event_name, mode, base, env,
                                                         stdin=f"touch '{marker}'\n")
                            self.assertNotEqual(result.returncode, 0)
                            self.assertNotEqual(result.returncode, 2, "exit 2 would come from the launcher")
                            self.assertEqual(result.stdout, "")
                            self.assertIn("run_guard.sh", result.stderr)
                            self.assertFalse(data.exists())
                            self.assertFalse(marker.exists(), "event stdin was executed as shell text")

    def test_contract_rejects_mutants_as_assertion_failures_without_execution(self):
        spec = self.spec()
        assert_hook_contract(self, spec)
        for name in ("bare_sh", "unexpected_args", "variable_without_braces", "unquoted_root",
                     "wrong_mode", "pretool_no_block", "onfailure_elsewhere", "missing_hook"):
            with self.subTest(mutant=name):
                changed = copy.deepcopy(spec)
                hook = changed["hooks"]["PreToolUse"][0]["hooks"][0]
                if name == "bare_sh":
                    hook["command"] = "sh"
                elif name == "unexpected_args":
                    hook["args"] = []
                elif name == "variable_without_braces":
                    hook["command"] = hook["command"].replace("${CLAUDE_PLUGIN_ROOT}", "$CLAUDE_PLUGIN_ROOT")
                elif name == "unquoted_root":
                    hook["command"] = hook["command"].replace(
                        '"${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh"', '${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh')
                elif name == "wrong_mode":
                    changed["hooks"]["UserPromptSubmit"][0]["hooks"][1]["command"] = expected_hook_command("UserPromptSubmit", "")
                elif name == "pretool_no_block":
                    del hook["onFailure"]
                elif name == "onfailure_elsewhere":
                    changed["hooks"]["PostToolUse"][0]["hooks"][0]["onFailure"] = "block"
                else:
                    changed["hooks"]["PreToolUse"][0]["hooks"].clear()
                with self.assertRaises(AssertionError):
                    assert_hook_contract(self, changed)
