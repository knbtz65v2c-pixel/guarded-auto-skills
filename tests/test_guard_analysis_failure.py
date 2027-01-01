"""Explicit failure policy for the Bash analyser, without executing any command."""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _no_system_python
from _root import PLUGIN


def tearDownModule():
    _no_system_python.check()


SCRIPT = PLUGIN / "hooks" / "guard" / "guard_hook.py"
EVENT = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
         "tool_input": {"command": "printf harmless-synthetic-input"},
         "session_id": "test", "cwd": "."}


class AnalysisFailure(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        spec = importlib.util.spec_from_file_location("guard_analysis_failure_test", SCRIPT)
        self.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.guard)
        patcher = mock.patch.multiple(
            self.guard, MODE="enforce", LOG=self.data / "hooks.jsonl",
            DIAGNOSTIC_LOG=self.data / "diagnostics.jsonl",
            OBSERVATION_LOG=self.data / "observations.jsonl",
            REFUSAL_LEDGER=self.data / "refusals.jsonl",
            INSTALL_KEY=self.data / "install_key",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        # Main() normally runs once in the isolated interpreter launched by
        # the wrapper. Each test uses a fresh module and temporary data paths.
        patcher = mock.patch.object(sys, "path", [str(SCRIPT.parent), *sys.path])
        patcher.start()
        self.addCleanup(patcher.stop)

    def json_object(self, raw, label):
        self.assertTrue(raw.strip(), f"{label} was empty")
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError) as exc:
            self.fail(f"{label} did not contain valid JSON ({type(exc).__name__[:64]})")
        self.assertIsInstance(parsed, dict, f"{label} must contain a JSON object")
        return parsed

    def invoke(self, event=EVENT, *, expect_output=True):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(event))), mock.patch("sys.stdout", out):
            try:
                code = self.guard.main()
            except Exception as exc:
                self.fail(f"main raised {type(exc).__name__[:64]}")
        self.assertEqual(code, 0)
        raw = out.getvalue()
        if not expect_output:
            self.assertFalse(raw.strip(), "silent event produced output")
            return None
        result = self.json_object(raw, "main stdout")
        self.assertIsNotNone(result)
        return result

    def specific(self, result):
        self.assertIsNotNone(result)
        self.assertIsInstance(result.get("hookSpecificOutput"), dict,
                              "missing or invalid hookSpecificOutput")
        return result["hookSpecificOutput"]

    def read_diagnostic(self, path):
        self.assertTrue(path.is_file(), "diagnostic file was not written")
        try:
            rows = path.read_text().splitlines()
        except (OSError, UnicodeError) as exc:
            self.fail(f"cannot read diagnostic ({type(exc).__name__[:64]})")
        self.assertTrue(rows, "diagnostic file was empty")
        return self.json_object(rows[-1], "last diagnostic row")

    def diagnostic(self):
        return self.read_diagnostic(self.guard.DIAGNOSTIC_LOG)

    def test_enforce_denies_analyser_worker_exception(self):
        with mock.patch.object(self.guard, "_destructive_rule",
                               side_effect=ValueError("private-ignored-exception-detail")):
            result = self.invoke()
        specific = self.specific(result)
        self.assertEqual(specific.get("hookEventName"), "PreToolUse")
        self.assertEqual(specific.get("permissionDecision"), "deny")
        self.assertIsInstance(specific.get("permissionDecisionReason"), str)
        self.assertIn("analysis failed", specific["permissionDecisionReason"])
        diagnostic = self.diagnostic()
        self.assertEqual(diagnostic.get("kind"), "hook_unhandled_error")
        self.assertEqual(diagnostic.get("fail_mode"), "closed")
        self.assertEqual(diagnostic.get("error_type"), "ValueError")
        self.assertNotIn("private-ignored-exception-detail", json.dumps(diagnostic) + json.dumps(result))
        self.assertNotIn(EVENT["tool_input"]["command"], json.dumps(diagnostic) + json.dumps(result))

    def test_shadow_reports_failure_without_deny(self):
        with mock.patch.object(self.guard, "MODE", "shadow"), \
             mock.patch.object(self.guard, "_destructive_rule", side_effect=ValueError("synthetic")):
            result = self.invoke()
        specific = self.specific(result)
        self.assertEqual(specific.get("hookEventName"), "PreToolUse")
        self.assertNotIn("permissionDecision", specific)
        self.assertIsInstance(specific.get("additionalContext"), str)
        self.assertIn("analysis failed", specific["additionalContext"])
        self.assertEqual(self.diagnostic().get("fail_mode"), "open")

    def test_off_does_not_invoke_analyser(self):
        with mock.patch.object(self.guard, "MODE", "off"), \
             mock.patch.object(self.guard, "_destructive_rule",
                               side_effect=ValueError("synthetic")) as analyser:
            self.assertIsNone(self.invoke(expect_output=False))
            analyser.assert_not_called()
        self.assertFalse(self.guard.DIAGNOSTIC_LOG.exists())

    def test_other_event_types_do_not_invoke_analyser(self):
        with mock.patch.object(self.guard, "_destructive_rule",
                               side_effect=ValueError("synthetic")) as analyser:
            self.assertIsNone(self.invoke({"hook_event_name": "UserPromptSubmit", "prompt": "Hello"}, expect_output=False))
            self.assertIsNone(self.invoke({"hook_event_name": "PreToolUse", "tool_name": "Read"}, expect_output=False))
            analyser.assert_not_called()
        self.assertFalse(self.guard.DIAGNOSTIC_LOG.exists())

    def test_ordinary_unmatched_command_remains_silent(self):
        with mock.patch.object(self.guard, "_destructive_rule", return_value=None), \
             mock.patch.object(self.guard, "_remembered_sandbox_refusal", return_value=False):
            self.assertIsNone(self.invoke(expect_output=False))
        self.assertFalse(self.guard.DIAGNOSTIC_LOG.exists())

    def test_diagnostic_failure_cannot_erase_failure_denial(self):
        with mock.patch.object(self.guard, "_destructive_rule", side_effect=ValueError("synthetic")), \
             mock.patch.object(self.guard, "_append_journal", side_effect=RuntimeError("simulated log failure")):
            result = self.invoke()
        self.assertEqual(self.specific(result).get("permissionDecision"), "deny")

    def test_existing_rule_denial_survives_logging_failure(self):
        with mock.patch.object(self.guard, "_destructive_rule", return_value="git-reset-hard"), \
             mock.patch.object(self.guard, "_append_journal", side_effect=RuntimeError("simulated log failure")):
            result = self.invoke()
        specific = self.specific(result)
        self.assertEqual(specific.get("permissionDecision"), "deny")
        self.assertIsInstance(specific.get("permissionDecisionReason"), str)
        self.assertIn("git-reset-hard", specific["permissionDecisionReason"])

    def test_repeat_lookup_exception_does_not_become_negative_match(self):
        with mock.patch.object(self.guard, "_destructive_rule", return_value=None), \
             mock.patch.object(self.guard, "_remembered_sandbox_refusal", side_effect=RuntimeError("synthetic")):
            result = self.invoke()
        self.assertEqual(self.specific(result).get("permissionDecision"), "deny")
        self.assertEqual(self.diagnostic().get("fail_mode"), "closed")

    def test_numeric_array_index_uses_only_ascii_decimal_digits(self):
        arrays = {"a": ["first", "second", "third"]}
        for spelling, expected in (("0", "first"), ("2", "third"), ("9", "")):
            with self.subTest(spelling=spelling):
                match = self.guard.VAR_REF.fullmatch("${a[" + spelling + "]}")
                self.assertIsNotNone(match)
                self.assertEqual(self.guard._var_value(match, {}, arrays, []), expected)
        # A decimal-looking Unicode digit is not an established shell
        # index. Both int-convertible and non-int-convertible spellings
        # must signal an unverifiable analysis, not select a value.
        for spelling in ("\N{SUPERSCRIPT TWO}", "\N{ARABIC-INDIC DIGIT TWO}",
                         "\N{FULLWIDTH DIGIT TWO}"):
            with self.subTest(spelling=spelling):
                self.assertTrue(spelling.isdigit())
                match = self.guard.VAR_REF.fullmatch("${a[" + spelling + "]}")
                self.assertIsNotNone(match)
                with self.assertRaisesRegex(ValueError, "unsupported numeric array index"):
                    self.guard._var_value(match, {}, arrays, [])

    def test_real_wrapper_preserves_analysis_failure_decision(self):
        # Inject only a deliberate synthetic exception into a disposable
        # source copy loaded by the genuine launcher. No shell command from
        # the event is ever run; the input is a benign printf string.
        copy = self.data / "plugin"
        shutil.copytree(PLUGIN, copy)
        hook = copy / "hooks" / "guard" / "guard_hook.py"
        text = hook.read_text()
        marker = 'if __name__ == "__main__":'
        self.assertEqual(text.count(marker), 1)
        text = text.replace(marker, 'def _destructive_rule(*args, **kwargs):\n'
                            '    raise ValueError("deliberately simulated internal failure")\n\n' + marker)
        hook.write_text(text)
        home = self.data / "home"
        home.mkdir()
        state = self.data / "wrapper-data"
        try:
            proc = subprocess.run(
                ["sh", str(copy / "hooks" / "run_guard.sh")],
                input=json.dumps(EVENT), text=True, capture_output=True, timeout=60,
                env={"PATH": os.environ["PATH"], "HOME": str(home),
                     "CLAUDE_PLUGIN_ROOT": str(copy), "CLAUDE_PLUGIN_DATA": str(state),
                     "GUARDED_AUTO_SKILLS_PYTHON": sys.executable,
                     "GUARDED_AUTO_SKILLS_MODE": "enforce"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            self.fail(f"wrapper execution failed ({type(exc).__name__[:64]})")
        self.assertEqual(proc.returncode, 0, "wrapper returned a nonzero exit status")
        self.assertTrue(proc.stdout.strip(), "wrapper stdout was empty")
        result = self.json_object(proc.stdout, "wrapper stdout")
        self.assertEqual(self.specific(result).get("permissionDecision"), "deny")
        record = self.read_diagnostic(state / "guard_diagnostics.jsonl")
        self.assertEqual(record.get("kind"), "hook_unhandled_error")
        self.assertEqual(record.get("fail_mode"), "closed")


if __name__ == "__main__":
    unittest.main()
