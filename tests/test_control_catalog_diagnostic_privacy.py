"""A catalog read/validation failure must not leak the installation path."""
import json
import shutil
import subprocess
import unittest

from test_plugin import Harness, PLUGIN, tearDownModule


class ControlCatalogDiagnosticPrivacy(Harness):
    def _check_catalog_failure(self, *, missing):
        # A synthetic installation path uniquely identifies a path leak, even if
        # a platform rewrites the temporary directory prefix during resolution.
        marker = "synthetic-private-installation-4bc91"
        copy = self.tmp / marker
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        catalog = copy / "hooks" / "guard" / "guard_core" / "controls_v1.json"
        if missing:
            catalog.unlink()
            expected_error = "FileNotFoundError"
        else:
            catalog.write_text("{", encoding="utf-8")
            expected_error = "JSONDecodeError"
        event = {"hook_event_name": "UserPromptSubmit", "session_id": "test-privacy",
                 "prompt": "Please audit the research sources"}
        proc = subprocess.run(["sh", str(copy / "hooks" / "run_guard.sh")],
                              input=json.dumps(event), text=True, capture_output=True,
                              env=self.env(CLAUDE_PLUGIN_ROOT=str(copy)), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("- Sources:", json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])
        text = (self.data / "guard_diagnostics.jsonl").read_text(encoding="utf-8")
        diagnostics = [json.loads(line) for line in text.splitlines()]
        rows = [row for row in diagnostics if row.get("kind") == "control_catalog_error"]
        self.assertEqual(len(rows), 1)  # no vacuous success by suppressing diagnostics
        self.assertEqual(rows[0]["error_type"], expected_error)
        self.assertEqual(rows[0]["source"], "guard_hook")
        self.assertEqual(rows[0]["fail_mode"], "open")  # telemetry only, not the guard decision
        self.assertNotIn(marker, text)
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn(str(self.tmp.resolve()), text)
        self.assertNotIn("catalog", rows[0])

    def test_missing_catalog_diagnostic_has_no_path(self):
        self._check_catalog_failure(missing=True)

    def test_malformed_catalog_diagnostic_has_no_path(self):
        self._check_catalog_failure(missing=False)


if __name__ == "__main__":
    unittest.main()
