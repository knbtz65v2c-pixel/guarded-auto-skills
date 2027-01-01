"""Regression tests for safe diagnostic appends through the real hint launcher."""
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _no_system_python  # noqa: E402
from _root import PLUGIN  # noqa: E402


def tearDownModule():
    _no_system_python.check()


class HintDiagnosticLinkSafety(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="hint-diagnostic-link-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.plugin = self.root / "plugin"
        shutil.copytree(PLUGIN, self.plugin, ignore=shutil.ignore_patterns("__pycache__"))
        # A benign internal error on every run; no prompt or command execution.
        (self.plugin / "hooks" / "hint" / "threshold.json").write_text('{"theta": 7}', encoding="utf-8")
        self.log = self.data / "skill_hint_diagnostics.jsonl"

    def run_hint(self):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home),
               "CLAUDE_PLUGIN_ROOT": str(self.plugin), "CLAUDE_PLUGIN_DATA": str(self.data),
               "GUARDED_AUTO_SKILLS_PYTHON": sys.executable, "GUARDED_AUTO_SKILLS_HINTS": "on"}
        # Isolate the test's own launcher and its children so an unexpected hang
        # can be stopped as a group instead of leaving a writer blocked on the pipe.
        with subprocess.Popen(["/bin/sh", str(self.plugin / "hooks" / "run_guard.sh"), "hint"],
                              text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, start_new_session=True) as process:
            try:
                stdout, stderr = process.communicate(
                    json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "benign prompt for hint processing"}),
                    timeout=30)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
                self.fail("the hint launcher did not return within 30 seconds")
            self.assertEqual(process.returncode, 0, stderr)
        if stdout.strip():
            self.assertNotIn("hookSpecificOutput", json.loads(stdout))
        return stdout

    def test_regular_file_is_private_and_append_only(self):
        self.assertEqual(self.run_hint(), "")
        self.assertEqual(stat.S_IMODE(self.log.stat().st_mode), 0o600)
        first = self.log.read_bytes()
        self.assertEqual(self.run_hint(), "")
        self.assertTrue(self.log.read_bytes().startswith(first))
        rows = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(set(row), {"at", "kind", "error_type", "where"})
            self.assertEqual((row["kind"], row["error_type"], row["where"]),
                             ("skill_hint_error", "ValueError", "load_theta"))

    def test_existing_symbolic_link_does_not_modify_target(self):
        target = self.root / "ordinary-file"
        target.write_bytes(b"unchanged\n")
        self.log.symlink_to(target)
        output = self.run_hint()
        self.assertEqual(target.read_bytes(), b"unchanged\n")
        self.assertTrue(self.log.is_symlink())
        self.assertIn("ELOOP", output)

    def test_dangling_symbolic_link_does_not_create_target(self):
        target = self.root / "not-created"
        self.log.symlink_to(target)
        output = self.run_hint()
        self.assertFalse(target.exists())
        self.assertTrue(self.log.is_symlink())
        self.assertIn("ELOOP", output)

    def test_hard_link_does_not_modify_alias(self):
        target = self.root / "ordinary-file"
        target.write_bytes(b"unchanged\n")
        os.link(target, self.log)
        self.run_hint()
        self.assertEqual(target.read_bytes(), b"unchanged\n")

    def test_named_pipe_does_not_block_hint(self):
        os.mkfifo(self.log, 0o600)
        self.run_hint()
        self.assertTrue(stat.S_ISFIFO(self.log.lstat().st_mode))

    def test_named_pipe_with_reader_receives_no_diagnostic(self):
        # With a live reader the nonblocking writer's open would succeed;
        # refusal must also check the file type, not just the open result.
        os.mkfifo(self.log, 0o600)
        reader = os.open(self.log, os.O_RDONLY | os.O_NONBLOCK)
        try:
            self.run_hint()
            self.assertEqual(os.read(reader, 65536), b"", "diagnostic was written into the pipe")
        finally:
            os.close(reader)
        self.assertTrue(stat.S_ISFIFO(self.log.lstat().st_mode))


if __name__ == "__main__":
    unittest.main()
