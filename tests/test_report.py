"""Tests of the guarded-auto-skills detection report (report/guarded_auto_skills_report.py). Standard library only.

The report is always run as the plugin skill runs it: `python -I report/guarded_auto_skills_report.py --data <dir>`, from
a synthetic project directory, with logs produced by the plugin's real hook launcher. Everything is written to a
per-test temporary directory.
"""
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _no_system_python  # noqa: E402  (first: stubs for the system Python before any child process)


def tearDownModule():
    _no_system_python.check()

from _root import PLUGIN  # noqa: E402
REPORT = PLUGIN / "report" / "guarded_auto_skills_report.py"
LAUNCHER = PLUGIN / "hooks" / "run_guard.sh"
CANARY = "zq-report-canary-5d1e"


def tree(root):
    h = hashlib.sha256()
    for p in sorted(x for x in Path(root).rglob("*") if x.is_file()):
        h.update(str(p.relative_to(root)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


class ReportHarness(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="guarded-auto-skills-report-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.project = self.tmp / "project"  # a synthetic user project; the report must not read or write it
        (self.project / "src").mkdir(parents=True)
        (self.project / "src" / "app.py").write_text(f"print('{CANARY}')\n")
        (self.project / "notes.md").write_text(f"secret {CANARY}\n")
        self.home = self.tmp / "home"
        self.home.mkdir()

    def env(self, **extra):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home),
               "CLAUDE_PLUGIN_ROOT": str(PLUGIN), "CLAUDE_PLUGIN_DATA": str(self.data),
               "GUARDED_AUTO_SKILLS_PYTHON": sys.executable}
        env.update(extra)
        return {k: v for k, v in env.items() if v is not None}

    def hook(self, event, **extra):
        proc = subprocess.run(["sh", str(LAUNCHER)], input=json.dumps(event), text=True, capture_output=True,
                              env=self.env(**extra), timeout=60, cwd=str(self.project))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def bash(self, command, **extra):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.project),
                          "session_id": "s-" + CANARY, "tool_input": {"command": command}}, **extra)

    def prompt(self, text):
        return self.hook({"hook_event_name": "UserPromptSubmit", "session_id": "s-" + CANARY, "prompt": text})

    def report(self, *args, data=True, stdout=True):
        argv = [sys.executable, "-I", str(REPORT)] + (["--data", str(self.data)] if data else []) + list(args)
        if stdout:
            argv.append("--stdout")
        proc = subprocess.run(argv, text=True, capture_output=True, timeout=120, cwd=str(self.project),
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def source(self, report, name):
        self.assertIn("sources", report, "not a full report (was a file written instead?)")
        return next(s for s in report["sources"] if s["source"] == name)


class Interface(unittest.TestCase):
    def test_skill_runs_exactly_the_report_with_plugin_variables(self):
        text = (PLUGIN / "skills" / "detection-report" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh" report --data "${CLAUDE_PLUGIN_DATA}"', text)
        self.assertNotIn("python3 -I", text, "a bare python3 can be the macOS stub that opens an install dialog")
        self.assertRegex(text, r"(?m)^disable-model-invocation: true$")

    def test_no_skill_grants_tools_beyond_read_grep_glob_ls(self):
        """The plugin directory accepts allowed-tools beyond plain Read, Grep, Glob and LS only from verified publishers."""
        import re
        files = sorted((PLUGIN / "skills").glob("*/SKILL*.md"))
        self.assertGreater(len(files), 40)
        for path in files:
            head = path.read_text(encoding="utf-8").split("---", 2)[1]
            for line in re.findall(r"(?mi)^allowed[-_]?tools\s*:(.*)$", head):
                tools = [t.strip() for t in line.split(",") if t.strip()]
                self.assertTrue(set(tools) <= {"Read", "Grep", "Glob", "LS"}, (path.name, line))
        self.assertNotIn("allowed-tools", (PLUGIN / "skills" / "detection-report" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertNotIn("allowed-tools", (PLUGIN / "skills" / "detection-report" / "SKILL.ru.md").read_text(encoding="utf-8"))

    def test_report_through_the_launcher_is_the_report(self):
        """The skill's command, run as written: same JSON as the script itself, exit code passed on."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "GUARDED_AUTO_SKILLS_PYTHON": sys.executable}
            via = subprocess.run(["/bin/sh", str(PLUGIN / "hooks" / "run_guard.sh"), "report", "--data", tmp, "--stdout"],
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(via.returncode, 0, via.stderr)
            direct = subprocess.run([sys.executable, "-I", str(REPORT), "--data", tmp, "--stdout"], capture_output=True,
                                    text=True, env=env, timeout=60)
            strip = lambda s: {k: v for k, v in json.loads(s).items() if k not in {"generated_at", "report_id"}}
            self.assertEqual(strip(via.stdout), strip(direct.stdout))
            bad = subprocess.run(["/bin/sh", str(PLUGIN / "hooks" / "run_guard.sh"), "report", "--no-such-option"],
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(bad.returncode, 2, "the report's exit code is passed on")



def load_report_module():
    """The report module loaded in-process from its file (it writes no bytecode)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("guarded_auto_skills_report_under_test", REPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SourceContract(unittest.TestCase):
    """A source returning the wrong shape is READ_FAILURE, never 'available, 0'."""

    def test_wrong_result_shape_is_a_contract_violation_not_a_silent_zero(self):
        module = load_report_module()
        cases = (("errors", lambda: []), ("errors", lambda: ([], [])), ("errors", lambda: ({}, {})),
                 ("errors", lambda: None), (None, lambda: []), (None, lambda: ([], {})))
        for queue, fn in cases:
            with self.subTest(queue=queue, result=repr(fn())):
                rows, status = module._source("probe", queue, fn)
                self.assertEqual((status["status"], status.get("unknown_kind"), status.get("error_class")),
                                 ("unknown", "READ_FAILURE", "ContractViolation"))
                self.assertEqual(rows, [])

    def test_right_shapes_stay_available(self):
        module = load_report_module()
        rows, status = module._source("probe", "errors", lambda: ([], {}))
        self.assertEqual((status["status"], status["rows"]), ("available", 0))
        rows, status = module._source("probe", None, lambda: {"k": 1})
        self.assertEqual((status["status"], status["rows"]), ("available", None))


class Unknowns(ReportHarness):
    def test_fresh_install_every_source_unknown_and_totals_null(self):
        report = json.loads(self.report())
        self.assertEqual(set(report["summary"]), {"errors"})
        self.assertEqual([s["source"] for s in report["sources"]],
                         ["errors:guard_blocks", "context:guard_reminders", "context:guard_launcher_health",
                          "context:guard_diagnostics"])
        for queue in ("errors",):
            self.assertIsNone(report["summary"][queue]["total"], "an unknown queue must not total 0")
            self.assertFalse(report["summary"][queue]["complete"])
        expected = {
            "errors:guard_blocks": ("UNAVAILABLE", "FILE_ABSENT"),
        }
        for name, (kind, reason) in expected.items():
            with self.subTest(source=name):
                s = self.source(report, name)
                self.assertEqual((s["status"], s.get("unknown_kind"), s.get("reason")), ("unknown", kind, reason))
                self.assertIsNone(s["rows"])
                self.assertTrue(s.get("reason_note"), "every unknown source carries an English reason note")

    def test_empty_and_unreadable_logs_are_unknown_not_zero(self):
        for content, kind in ((b"", "MISSING_HISTORY"), (b"not json\n[1]\n", "READ_FAILURE"),
                              (b"\xff\xfe\n", "READ_FAILURE")):
            with self.subTest(content=content):
                (self.data / "guard_hooks.jsonl").write_bytes(content)
                report = json.loads(self.report())
                s = self.source(report, "errors:guard_blocks")
                self.assertEqual((s["status"], s.get("unknown_kind"), s["rows"]), ("unknown", kind, None))
                self.assertIsNone(report["summary"]["errors"]["total"])

    def test_without_a_data_directory_nothing_is_written(self):
        for args in ((), ("--data", ""), ("--data", " "), ("--data", "."), ("--data", "project"),
                     ("--data", "${CLAUDE_PLUGIN_DATA}"), ("--data", str(self.tmp / "missing"))):
            with self.subTest(args=args):
                proc = subprocess.run([sys.executable, "-I", str(REPORT), *args], text=True, capture_output=True,
                                      cwd=str(self.project), env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
                self.assertEqual(proc.returncode, 0, proc.stderr)
                report = json.loads(proc.stdout)
                s = self.source(report, "errors:guard_blocks")
                self.assertEqual((s.get("unknown_kind"), s.get("reason")), ("NOT_PROVIDED", "NO_DATA_DIR"))
        self.assertFalse((self.tmp / "missing").exists())
        self.assertFalse((self.project / "reports").exists(), "the report wrote into the project")


class FromRealGuardLogs(ReportHarness):
    def fill(self):
        for command in ("git reset --hard", "git reset --hard", "git clean -fd", "git stash drop", "ls -la"):
            self.bash(command)
        self.bash("git reset --hard", GUARDED_AUTO_SKILLS_MODE="shadow")
        self.prompt("Please fix the failing test and commit the patch")
        self.prompt("Check this formula and the p-value")

    def test_blocked_commands_become_error_rows_with_the_row_contract(self):
        self.fill()
        report = json.loads(self.report())
        s = self.source(report, "errors:guard_blocks")
        self.assertEqual(s["status"], "available")
        rows = {r["source_identity"]["item_key"]["rule"]: r for r in report["queues"]["errors"]}
        self.assertEqual(set(rows), {"git-reset-hard", "git-clean-force", "git-stash-drop"})
        self.assertEqual((rows["git-reset-hard"]["facts"]["blocked"],
                          rows["git-reset-hard"]["facts"]["warned_in_shadow_mode"]), (2, 1))
        self.assertEqual(rows["git-clean-force"]["facts"]["distinct_sessions"], 1)
        hook_sha = hashlib.sha256((PLUGIN / "hooks/guard/guard_hook.py").read_bytes()).hexdigest()
        log_sha = hashlib.sha256((self.data / "guard_hooks.jsonl").read_bytes()).hexdigest()
        for row in rows.values():
            self.assertEqual(row["provenance"], {"origin": "guard_decision_log", "raw_text_included": False})
            self.assertEqual(row["detector"]["module_sha256_now"], hook_sha)
            self.assertEqual(row["source_identity"]["sha256"], log_sha)
            self.assertEqual(row["uncertainty"], {"status": "unknown", "unknown_kind": "NOT_CALIBRATED"})
            self.assertEqual((row["review_status"], row["promotion"]), ("unreviewed", "none"))
            self.assertRegex(row["row_id"], r"^DR-[0-9a-f]{20}$")
        reminders = self.source(report, "context:guard_reminders")["details"]["reminders_by_class"]
        self.assertEqual(reminders.get("change"), 1)
        self.assertGreaterEqual(reminders.get("math", 0), 1)
        # the guard log is the only source of the errors queue: once it is read, the queue is complete
        self.assertEqual(report["summary"]["errors"]["rows_from_available_sources"], 3)
        self.assertEqual((report["summary"]["errors"]["total"], report["summary"]["errors"]["complete"]), (3, True))

    def test_launcher_failures_are_reported_as_guard_health(self):
        empty = self.tmp / "empty-bin"
        empty.mkdir()
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{empty}:/bin")
        self.assertIn("NOT protecting", out)
        report = json.loads(self.report())
        health = self.source(report, "context:guard_launcher_health")
        self.assertEqual(health["status"], "available")
        self.assertEqual(health["details"]["failures_by_kind"], {"no_working_python": 1})
        self.assertFalse(health["details"]["interpreter_pinned"])


class RuleList(ReportHarness):
    """The report takes the rule names from the guard (BLOCK_RULES in guard_hook.py, one place). Every rule the guard
    can name becomes a report row; a rule name the report does not know makes the errors queue incomplete (red if
    the report keeps its own list, which lacks rules the guard returns)."""

    def block_rules(self):
        hook = (PLUGIN / "hooks" / "guard" / "guard_hook.py").read_text(encoding="utf-8")
        return ast.literal_eval(re.search(r"^BLOCK_RULES = (\([^)]*\))", hook, re.M).group(1))

    def logged(self, rules):
        self.bash("git reset --hard")
        log = self.data / "guard_hooks.jsonl"
        template = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(template["rules"], ["git-reset-hard"])
        log.write_text("".join(json.dumps(dict(template, rules=[r])) + "\n" for r in rules), encoding="utf-8")

    def test_the_report_reads_the_rule_list_of_the_guard(self):
        self.assertEqual(load_report_module().GUARD_RULES, self.block_rules())
        hook = (PLUGIN / "hooks" / "guard" / "guard_hook.py").read_text(encoding="utf-8")
        for rule in self.block_rules():
            with self.subTest(rule=rule):
                self.assertGreaterEqual(hook.count(f'"{rule}"'), 2, "a listed rule the guard never returns")

    def test_every_guard_rule_is_a_report_row(self):
        rules = self.block_rules()
        self.logged(rules)
        report = json.loads(self.report())
        rows = {r["source_identity"]["item_key"]["rule"] for r in report["queues"]["errors"]}
        self.assertEqual(rows, set(rules))
        details = self.source(report, "errors:guard_blocks")["details"]
        self.assertEqual((details["unknown_rule_entries"], details["rule_list_entries"]), (0, len(rules)))
        self.assertEqual((report["summary"]["errors"]["complete"], report["summary"]["errors"]["total"]),
                         (True, len(rules)))

    def test_a_dropped_or_unreadable_row_makes_the_queue_incomplete(self):
        for name, damage in (("rules not a list", lambda t: json.dumps(dict(t, rules="git-reset-hard")) + "\n"),
                             ("decision unknown", lambda t: json.dumps(dict(t, decision="maybe")) + "\n"),
                             ("line not JSON", lambda t: json.dumps(t)[:-5] + "\n")):
            with self.subTest(damage=name):
                self.logged(["git-reset-hard", "git-clean-force"])
                log = self.data / "guard_hooks.jsonl"
                lines = log.read_text(encoding="utf-8").splitlines(keepends=True)
                log.write_text(lines[0] + damage(json.loads(lines[1])), encoding="utf-8")
                report = json.loads(self.report())
                summary = report["summary"]["errors"]
                rows = {r["source_identity"]["item_key"]["rule"] for r in report["queues"]["errors"]}
                self.assertEqual(rows, {"git-reset-hard"})
                self.assertEqual((summary["complete"], summary["total"]), (False, None))
                self.assertEqual(summary["dropped_entries"] + summary["rejected_lines"], 1)

    def test_an_unknown_rule_name_makes_the_queue_incomplete(self):
        self.logged(["git-reset-hard", "no-such-rule"])
        report = json.loads(self.report())
        summary = report["summary"]["errors"]
        self.assertEqual((summary["complete"], summary["total"], summary["unknown_rule_entries"]), (False, None, 1))
        rows = {r["source_identity"]["item_key"]["rule"] for r in report["queues"]["errors"]}
        self.assertEqual(rows, {"git-reset-hard"})


class Privacy(ReportHarness):
    def test_no_raw_text_no_paths_and_foreign_values_are_rejected(self):
        self.bash("git reset --hard # " + CANARY)
        self.prompt("Please fix and commit " + CANARY)
        planted = [
            {"at": "2000-01-01T10:00:00+00:00", "event": "PreToolUse", "decision": "deny",
             "rules": ["git-reset-hard", CANARY, str(self.project)], "session_id": str(self.project),
             "command": "rm -rf " + str(self.project), "note": CANARY},
            {"at": CANARY, "event": "PreToolUse", "decision": "deny", "rules": ["git-clean-force"]},
            {"at": "2000-01-01T10:00:00+00:00", "event": "UserPromptSubmit", "decision": "context",
             "rules": ["change", "text " + CANARY], "prompt": CANARY},
        ]
        with (self.data / "guard_hooks.jsonl").open("a", encoding="utf-8") as fh:
            for row in planted:
                fh.write(json.dumps(row) + "\n")
        (self.data / "guard_diagnostics.jsonl").write_text(
            json.dumps({"kind": "Text with " + CANARY, "path": str(self.tmp)}) + "\n"
            + json.dumps({"kind": "hook_unhandled_error"}) + "\n")
        (self.data / "launcher_failures.jsonl").write_text(json.dumps({"kind": CANARY, "at": str(self.tmp)}) + "\n")
        text = self.report()
        self.assertNotIn(CANARY, text)
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn(str(Path(self.tmp).resolve()), text)
        self.assertIsNone(re.search(r'"/(Users|home|private|var|tmp)/', text), "an absolute path leaked")
        report = json.loads(text)
        guard = self.source(report, "errors:guard_blocks")["details"]
        self.assertIn("entries[].rules[]", guard["rejected_fields"])
        self.assertIn("entries[].at", guard["rejected_fields"])
        diag = self.source(report, "context:guard_diagnostics")["details"]
        self.assertEqual(diag["diagnostics_by_kind"], {"hook_unhandled_error": 1})
        self.assertEqual(diag["other_kinds"], 1)


class DataBoundary(ReportHarness):
    """Symlinks must not move reading or writing outside the data directory (realpath check).
    Only isolated fixtures under the per-test temporary directory are used."""

    def setUp(self):
        super().setUp()
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def guard_entry(self):
        return json.dumps({"at": "2000-01-01T10:00:00+00:00", "event": "PreToolUse", "decision": "deny",
                           "rules": ["git-reset-hard"]}) + "\n"

    def test_reports_symlink_out_of_the_data_dir_is_refused(self):
        os.symlink(self.outside, self.data / "reports")
        proc = subprocess.run([sys.executable, "-I", str(REPORT), "--data", str(self.data)], text=True,
                              capture_output=True, cwd=str(self.project),
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
        self.assertEqual(list(self.outside.iterdir()), [], "the report was written outside the data directory")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("outside the data directory", proc.stderr + proc.stdout)

    def test_dangling_reports_symlink_out_of_the_data_dir_is_refused(self):
        os.symlink(self.outside / "not-yet", self.data / "reports")
        proc = subprocess.run([sys.executable, "-I", str(REPORT), "--data", str(self.data)], text=True,
                              capture_output=True, cwd=str(self.project),
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
        self.assertEqual(list(self.outside.iterdir()), [], "a directory or file was created outside")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("outside the data directory", proc.stderr + proc.stdout)

    def test_reports_as_a_regular_file_is_a_clean_refusal(self):
        (self.data / "reports").write_text("not a directory\n")
        proc = subprocess.run([sys.executable, "-I", str(REPORT), "--data", str(self.data)], text=True,
                              capture_output=True, cwd=str(self.project),
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertNotIn(str(self.tmp), proc.stderr + proc.stdout)
        self.assertNotIn(str(self.tmp.resolve()), proc.stderr + proc.stdout)
        self.assertIn("refused: reports/", proc.stderr)
        self.assertEqual((self.data / "reports").read_text(), "not a directory\n")

    def test_input_log_symlinked_out_of_the_data_dir_is_not_read(self):
        for name in ("guard_hooks.jsonl", "launcher_failures.jsonl", "guard_diagnostics.jsonl"):
            (self.outside / name).write_text(self.guard_entry() if name.startswith("anti") and "hooks" in name
                                             else json.dumps({"kind": "pin_failed"}) + "\n")
            os.symlink(self.outside / name, self.data / name)
        report = json.loads(self.report())
        for source in ("errors:guard_blocks", "context:guard_reminders", "context:guard_launcher_health",
                       "context:guard_diagnostics"):
            with self.subTest(source=source):
                s = self.source(report, source)
                self.assertEqual((s["status"], s.get("unknown_kind"), s.get("reason")),
                                 ("unknown", "READ_FAILURE", "OUTSIDE_DATA_DIR"))
                self.assertTrue(s.get("reason_note"))
        self.assertEqual(report["queues"]["errors"], [])

    def test_symlink_that_stays_inside_the_data_dir_is_read(self):
        (self.data / "real-log.jsonl").write_text(self.guard_entry())
        os.symlink(self.data / "real-log.jsonl", self.data / "guard_hooks.jsonl")
        report = json.loads(self.report())
        self.assertEqual(self.source(report, "errors:guard_blocks")["status"], "available")


class DiagnosticKinds(ReportHarness):
    def test_vocabulary_equals_the_kinds_the_guard_code_can_write(self):
        module = load_report_module()
        written = set()
        for path in (PLUGIN / "hooks/guard/guard_hook.py", PLUGIN / "hooks/guard/guard_core/observations.py",
                     PLUGIN / "hooks/run_guard.sh"):
            text = path.read_text(encoding="utf-8")
            written |= set(re.findall(r'_diagnostic\("([a-z_]+)"', text)) | set(re.findall(r'"kind": "([a-z_]+)"', text))
            written |= set(re.findall(r'\bnote_link ([a-z_]+)', text))  # the launcher's link notes
        self.assertEqual(set(module.DIAGNOSTIC_KINDS), written)

    def test_identifier_shaped_text_in_a_kind_is_not_copied(self):
        (self.data / "guard_diagnostics.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (
            {"kind": "hook_unhandled_error"}, {"kind": "zq_private_note_" + CANARY.replace("-", "_")},
            {"kind": "private_project_name"})))
        text = self.report()
        self.assertNotIn("zq_private_note", text)
        self.assertNotIn("private_project_name", text)
        details = self.source(json.loads(text), "context:guard_diagnostics")["details"]
        self.assertEqual(details["diagnostics_by_kind"], {"hook_unhandled_error": 1})
        self.assertEqual(details["other_kinds"], 2)


class StdoutContract(ReportHarness):
    def test_saving_run_prints_every_field_the_skill_asks_for(self):
        out = json.loads(self.report(stdout=False))
        skill = (PLUGIN / "skills" / "detection-report" / "SKILL.md").read_text(encoding="utf-8")
        for field in ("total", "unknown_sources", "reason_note", "written"):
            self.assertIn(f"`{field}`", skill, f"the skill does not name {field}")
        self.assertIn("written", out)
        self.assertIn("total", out["summary"]["errors"])
        self.assertTrue(out["unknown_sources"], "a fresh install has unknown sources")
        for item in out["unknown_sources"]:
            self.assertEqual(set(item), {"source", "queue", "unknown_kind", "reason", "reason_note"})
            self.assertTrue(item["reason_note"], item["source"])


class Writes(ReportHarness):
    def snapshot(self):
        return {"plugin": tree(PLUGIN), "project": tree(self.project), "home": tree(self.home),
                "data": {str(p.relative_to(self.data)): p.read_bytes() for p in self.data.rglob("*")
                         if p.is_file() and "pycache" not in p.parts}}

    def test_writes_one_new_file_in_data_reports_and_nothing_else(self):
        self.bash("git reset --hard")
        before = self.snapshot()
        out = json.loads(self.report(stdout=False))
        after = self.snapshot()
        self.assertEqual((after["plugin"], after["project"], after["home"]),
                         (before["plugin"], before["project"], before["home"]))
        new = set(after["data"]) - set(before["data"])
        self.assertEqual(len(new), 1)
        (name,) = new
        self.assertRegex(name, r"^reports/detection-report-\d{8}T\d{6}Z(-\d+)?\.json$")
        self.assertEqual(out["written"], name)
        self.assertEqual({k: v for k, v in after["data"].items() if k != name}, before["data"])
        self.assertEqual(oct((self.data / name).stat().st_mode & 0o777), "0o600")

    def test_an_existing_report_file_is_never_overwritten(self):
        import time as _time
        reports = self.data / "reports"
        reports.mkdir()
        now = int(_time.time())
        taken = {}
        for second in range(now - 1, now + 6):  # every unsuffixed name the run could pick in this window
            name = "detection-report-" + _time.strftime("%Y%m%dT%H%M%SZ", _time.gmtime(second)) + ".json"
            (reports / name).write_text("earlier report\n")
            taken[name] = "earlier report\n"
        out = json.loads(self.report(stdout=False))
        for name, content in taken.items():
            self.assertEqual((reports / name).read_text(), content, f"{name} was overwritten")
        self.assertRegex(out.get("written", ""), r"-\d+\.json$", "a taken name must get a suffix, not be reused")

    def test_stdout_mode_writes_nothing(self):
        self.bash("git reset --hard")
        before = self.snapshot()
        json.loads(self.report())
        self.assertEqual(self.snapshot(), before)

    def test_runs_leave_no_bytecode_in_the_plugin_even_without_minus_b(self):
        before = tree(PLUGIN)
        proc = subprocess.run([sys.executable, "-I", str(REPORT), "--data", str(self.data), "--stdout"],
                              capture_output=True, text=True, cwd=str(self.project),
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(tree(PLUGIN), before)

    def test_report_names_its_own_exact_bytes(self):
        report = json.loads(self.report())
        self.assertEqual(report["module_sha256"], hashlib.sha256(REPORT.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
