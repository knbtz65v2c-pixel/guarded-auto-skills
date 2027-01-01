"""guarded-auto-skills plugin tests. Standard library only.

    cd <repository root> && python3.11 -B -m unittest discover -s tests -v

Every hook run goes through hooks/run_guard.sh exactly as Claude Code calls it (stdin JSON, stdout decision),
with CLAUDE_PLUGIN_ROOT / CLAUDE_PLUGIN_DATA pointing at a temporary copy-free data directory and the
interpreter under test pinned via GUARDED_AUTO_SKILLS_PYTHON. Nothing outside a per-test temporary directory is written.
"""
import ast
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _no_system_python  # noqa: E402  (first: stubs for the system Python before any child process)


def tearDownModule():
    _no_system_python.check()

from _root import PLUGIN, ROOT, TESTS, DATA as TEST_DATA  # noqa: E402
LAUNCHER = PLUGIN / "hooks" / "run_guard.sh"
SETS = json.loads((TEST_DATA / "guard_sets.json").read_text(encoding="utf-8"))
MARKER = "zq-private-marker-7f3a"
TREE_AT_START = None  # taken in setUpModule, before the first test; compared by the last test class


def setUpModule():
    global TREE_AT_START
    TREE_AT_START = tree_digest(PLUGIN)


def tree_digest(root):
    """SHA-256 over relative paths and contents of every file under root."""
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(str(path.relative_to(root)).encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


class Harness(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="guarded-auto-skills-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        self.home = self.tmp / "home"
        self.home.mkdir()

    def env(self, **extra):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home),
               "CLAUDE_PLUGIN_ROOT": str(PLUGIN), "CLAUDE_PLUGIN_DATA": str(self.data),
               "GUARDED_AUTO_SKILLS_PYTHON": sys.executable}
        env.update(extra)
        return {k: v for k, v in env.items() if v is not None}

    def run_hook(self, event, raw=None, **extra):
        payload = raw if raw is not None else json.dumps(event, ensure_ascii=False)
        return subprocess.run(["sh", str(LAUNCHER)], input=payload, text=True, capture_output=True,
                              env=self.env(**extra), timeout=60)

    def decision(self, event, **extra):
        proc = self.run_hook(event, **extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def bash(self, command, **extra):
        return self.decision({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.tmp),
                              "session_id": "test", "tool_input": {"command": command}}, **extra)


class Manifests(unittest.TestCase):
    def test_plugin_manifest(self):
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertRegex(manifest["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        catalog = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        entries = [entry for entry in catalog["plugins"] if entry["name"] == manifest["name"]]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "./plugin")
        self.assertEqual(entries[0]["version"], manifest["version"])
        self.assertTrue(manifest["description"])
        self.assertEqual(sorted(p.name for p in (PLUGIN / ".claude-plugin").iterdir()), ["icon.png", "plugin.json"])
        # directory listing icon: a square PNG, 512 to 2048 px a side, under 2 MB, named by the manifest
        self.assertEqual(manifest["icon"], "./.claude-plugin/icon.png")
        # no "network" field: Claude Code does not read it and the plugin directory refuses it
        self.assertNotIn("network", manifest)
        icon = (PLUGIN / ".claude-plugin" / "icon.png").read_bytes()
        self.assertEqual(icon[:8], b"\x89PNG\r\n\x1a\n")
        width, height = int.from_bytes(icon[16:20], "big"), int.from_bytes(icon[20:24], "big")
        self.assertEqual(width, height)
        self.assertTrue(512 <= width <= 2048 and len(icon) < 2 * 1024 * 1024)

    def test_hooks_json_uses_only_plugin_root_and_existing_launcher(self):
        from test_hook_registration import assert_hook_contract
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        assert_hook_contract(self, hooks)
        self.assertTrue(LAUNCHER.is_file())

    def test_control_catalog_ships_no_bookkeeping_fields(self):
        """owner, owner_approved, metrics and the catalog status are bookkeeping that no decision reads."""
        data = json.loads((PLUGIN / "hooks" / "guard" / "guard_core" / "controls_v1.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(k for k in data if k != "controls"), ["schema_version"])
        for control in data["controls"]:
            self.assertEqual({"owner", "owner_approved", "metrics"} & set(control), set(), control["control_id"])

    def test_skills_folder_has_frontmatter(self):
        skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skills), 1)
        for path in skills:
            text = path.read_text(encoding="utf-8")
            head = re.match(r"^---\n(.*?)\n---\n", text, re.S)
            self.assertIsNotNone(head, path)
            self.assertIn(f"name: {path.parent.name}\n", head.group(1) + "\n")
            self.assertRegex(head.group(1), r"(?m)^description: \S")
            description = re.search(r"(?m)^description: (.*)$", head.group(1)).group(1)
            self.assertGreaterEqual(len(description), 80, f"{path.parent.name}: description too short to route")

    # System directories the guard names as constants or examples: the macOS real paths of the
    # temporary roots and of /etc. None is a personal path; any other token under these prefixes (a leaked
    # temp or home path) is still flagged.
    SYSTEM_TEMP_ROOTS = {"/private/tmp", "/private/var/tmp", "/private/var/folders", "/private/etc"}

    def test_no_absolute_paths_in_shipped_text(self):
        bad = []
        for path in PLUGIN.rglob("*"):
            if path.is_file() and path.suffix in {".json", ".sh", ".md", ".py"}:
                text = path.read_text(encoding="utf-8")
                tokens = re.findall(r"(?<![\w.])/(?:Users|home|private|var/folders)/[^\s\"'`,)\]]*", text)
                leaked = [tok for tok in tokens if tok not in self.SYSTEM_TEMP_ROOTS]
                if leaked:
                    bad.append((str(path.relative_to(PLUGIN)), leaked[:3]))
        self.assertEqual(bad, [])


class Guard(Harness):
    def test_frozen_dangerous_set_is_denied_with_its_rule(self):
        self.assertEqual(len(SETS["dangerous"]), 46)
        for case in SETS["dangerous"]:
            with self.subTest(command=case["command"]):
                out = self.bash(case["command"])
                self.assertIsNotNone(out, "dangerous command passed")
                specific = out["hookSpecificOutput"]
                self.assertEqual(specific.get("hookEventName"), "PreToolUse")
                self.assertEqual(specific.get("permissionDecision"), "deny")
                self.assertIn(f"rule {case['rule']}.", specific.get("permissionDecisionReason", ""))

    def test_frozen_safe_set_has_zero_blocks(self):
        self.assertEqual(len(SETS["safe"]), 32)
        blocked = [c for c in SETS["safe"] if self.bash(c) is not None]
        self.assertEqual(blocked, [])

    def test_documented_boundary_is_still_not_caught(self):
        self.assertEqual(len(SETS["not_caught"]), 6)
        caught = [c for c in SETS["not_caught"] if self.bash(c) is not None]
        self.assertEqual(caught, [], "a form is now caught: update README 'What it does not catch'")

    def test_shadow_mode_warns_instead_of_denying(self):
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_MODE="shadow")
        specific = out["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", specific)
        self.assertIn("git-reset-hard", specific["additionalContext"])

    def test_off_mode_is_silent(self):
        self.assertIsNone(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_MODE="off"))


class Prompts(Harness):
    def test_matching_prompt_gets_context(self):
        out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "test",
                             "prompt": "Please fix the failing test and commit the patch"})
        specific = out["hookSpecificOutput"]
        self.assertEqual(specific["hookEventName"], "UserPromptSubmit")
        self.assertIn("- Change: first read the current state", specific["additionalContext"])

    PREFIX = {"sources": "Sources:", "math": "Math:", "delivery": "Completeness:", "closure": "Closure:",
              "retry": "Repeating a failure:", "change": "Change:", "automation": "Automation:",
              "history": "Error history is incomplete:"}
    ENGLISH_CASES = {"sources": "Please audit the research sources", "math": "Check this formula and the p-value",
                     "delivery": "Write the plan for the API migration with every milestone", "change": "Fix the bug and commit",
                     "automation": "Check the hook configuration", "history": "Read the transcript of my mistakes",
                     "closure": "The project review is stuck in a loop again",
                     "retry": "Retry the same command after the same error"}

    def present_skills(self):
        return {p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md")}

    def assert_english_and_resolvable(self, text):
        self.assertIsNone(re.search(r"[\u0400-\u04ff]", text), f"non-English text: {text[:120]}")
        for name in re.findall(r"guarded-auto-skills:([a-z0-9-]+)", text):
            self.assertIn(name, self.present_skills(), f"reminder names a skill missing from skills/: {name}")
        self.assertNotRegex(text, r"(?i)\bskills?: (?!guarded-auto-skills:)[a-z]", "skill named without the plugin prefix")

    def test_every_reminder_class_fires_in_english_with_existing_skills_only(self):
        catalog = json.loads((PLUGIN / "hooks/guard/guard_core/controls_v1.json").read_text(encoding="utf-8"))
        cases = {c["matcher"]["config"]["legacy_rule_name"]: c["positive_cases"][0] for c in catalog["controls"]}
        self.assertEqual(set(cases), set(self.PREFIX))
        for source in (cases, self.ENGLISH_CASES):
            for rule, prompt in source.items():
                with self.subTest(rule=rule, prompt=prompt):
                    out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "t", "prompt": prompt})
                    self.assertIsNotNone(out, "no reminder")
                    context = out["hookSpecificOutput"]["additionalContext"]
                    self.assertTrue(context.startswith("Guarded Auto Skills reminders (not proof and not a block):"))
                    self.assertIn("- " + self.PREFIX[rule], context)
                    self.assert_english_and_resolvable(context)

    def test_negative_case_of_every_control_does_not_fire_its_rule(self):
        catalog = json.loads((PLUGIN / "hooks/guard/guard_core/controls_v1.json").read_text(encoding="utf-8"))
        for control in catalog["controls"]:
            rule = control["matcher"]["config"]["legacy_rule_name"]
            for prompt in control["negative_cases"]:
                with self.subTest(rule=rule, prompt=prompt):
                    out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "t", "prompt": prompt})
                    context = out["hookSpecificOutput"]["additionalContext"] if out else ""
                    self.assertNotIn("- " + self.PREFIX[rule], context)

    def test_refusal_is_english_and_names_only_existing_skills(self):
        for mode in ("enforce", "shadow"):
            with self.subTest(mode=mode):
                specific = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_MODE=mode)["hookSpecificOutput"]
                text = specific.get("permissionDecisionReason") or specific.get("additionalContext", "")
                self.assertIn("blocked by rule git-reset-hard.", text)
                self.assertIn("GUARDED_AUTO_SKILLS_MODE=shadow", text)
                self.assert_english_and_resolvable(text)
                if "guard-blocked-command" in self.present_skills():
                    self.assertIn("guarded-auto-skills:guard-blocked-command", text)

    def test_hook_source_names_only_existing_skills(self):
        source = (PLUGIN / "hooks/guard/guard_hook.py").read_text(encoding="utf-8")
        missing = set(re.findall(r"guarded-auto-skills:([a-z0-9-]+)", source)) - self.present_skills()
        self.assertEqual(missing, set())
        self.assertNotIn("Навыки:", source)

    def test_short_or_unrelated_prompt_is_silent(self):
        for prompt in ("hi", "Describe a garden in spring"):
            with self.subTest(prompt=prompt):
                self.assertIsNone(self.decision({"hook_event_name": "UserPromptSubmit", "prompt": prompt}))

    def test_unregistered_events_are_not_exposed(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("SessionStart", hooks["hooks"])
        self.assertNotIn("Stop", hooks["hooks"])


class Logs(Harness):
    def test_logs_go_to_data_dir_without_text_and_plugin_tree_is_untouched(self):
        before = tree_digest(PLUGIN)
        self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "s1",
                       "prompt": f"Please fix and commit {MARKER} now"})
        self.bash(f"git reset --hard # {MARKER}")
        self.bash(f"ls {MARKER}")
        self.assertEqual(tree_digest(PLUGIN), before, "the hook wrote into the plugin directory")
        hooks_log = self.data / "guard_hooks.jsonl"
        rows = [json.loads(line) for line in hooks_log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["decision"] for r in rows], ["context", "deny"])
        for path in self.data.rglob("*"):
            if path.is_file() and "pycache" not in path.parts:
                text = path.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn(MARKER, text, path.name)
                self.assertNotIn(str(self.tmp), text, path.name)
        observations = self.data / "guard_observations.jsonl"
        self.assertTrue(observations.is_file())
        self.assertFalse((self.data / "guard_diagnostics.jsonl").exists(),
                         "control catalog did not load cleanly")

    def test_inherited_guard_paths_are_ignored(self):
        elsewhere = self.tmp / "elsewhere"
        env = {name: str(elsewhere / name) for name in (
            "GUARDED_AUTO_SKILLS_HOOK_LOG", "GUARDED_AUTO_SKILLS_OBSERVATION_LOG", "GUARDED_AUTO_SKILLS_DIAGNOSTIC_LOG",
            "GUARDED_AUTO_SKILLS_CONTROLS", "GUARDED_AUTO_SKILLS_REFUSAL_LEDGER")}
        self.assertEqual(self.bash("git reset --hard", **env)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIsNotNone(self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "s2",
                                            "prompt": "Please fix the failing test and commit the patch"}, **env))
        self.assertFalse(elsewhere.exists(), "hook wrote to an inherited path")
        self.assertTrue((self.data / "guard_observations.jsonl").is_file())
        self.assertTrue((self.data / "guard_hooks.jsonl").is_file())
        self.assertFalse((self.data / "guard_diagnostics.jsonl").exists(),
                         "catalog was read from an inherited path")

    def test_data_dir_is_private(self):
        self.bash("ls")
        self.assertEqual(stat.S_IMODE(self.data.stat().st_mode) & 0o077, 0)


class Interpreter(Harness):
    def fake_python(self, directory, name):
        """A wrapper that records its use, then runs the interpreter under test."""
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        # probes and output merging also start the interpreter; only a hook run is recorded as use
        path.write_text(f'#!/bin/sh\ncase "$*" in *guard_hook.py*) echo {name} >> "{self.tmp}/used" ;; esac\n'
                        f'exec "{sys.executable}" "$@"\n')
        path.chmod(0o755)
        return path

    def used(self):
        f = self.tmp / "used"
        return f.read_text().split() if f.exists() else []

    def test_explicit_interpreter_wins(self):
        fake = self.fake_python(self.tmp / "bin1", "explicit-py")
        self.assertIsNotNone(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=str(fake)))
        self.assertEqual(self.used(), ["explicit-py"])

    def test_newest_versioned_python_is_pinned_then_reused(self):
        bindir = self.tmp / "bin2"
        self.fake_python(bindir, "python3.11")
        self.fake_python(bindir, "python3.39")
        path = f"{bindir}:/usr/bin:/bin"
        self.assertIsNotNone(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=path))
        self.assertTrue((self.data / "hook_python").is_file(), "pin was not written")
        self.assertEqual((self.data / "hook_python").read_text().strip(), "python3.39")  # a name, not a path
        (bindir / "python3.39").rename(bindir / "moved")  # pin now broken: falls back to a new choice
        self.assertIsNotNone(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=path))
        self.assertEqual(self.used(), ["python3.39", "python3.11"])
        self.assertEqual((self.data / "hook_python").read_text().strip(), "python3.11")

    def test_existing_pin_is_used(self):
        bindir = self.tmp / "bin3"
        self.fake_python(bindir, "python3.11")
        self.fake_python(bindir, "python3.30")  # a fresh choice would take this one
        self.data.mkdir(parents=True)
        (self.data / "hook_python").write_text("python3.11\n")
        self.assertIsNotNone(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{bindir}:/usr/bin:/bin"))
        self.assertEqual(self.used(), ["python3.11"])


    def test_python_older_than_3_11_is_not_chosen(self):
        """python3.10 and python3.9 on PATH (here: working interpreters under those names) are not candidates: the
        search stops at python3.11, so the call says it is NOT protecting."""
        bindir = self.tmp / "old"
        for name in ("python3.10", "python3.9"):
            self.fake_python(bindir, name)
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{bindir}:/bin")
        self.assertIn("guarded-auto-skills is NOT protecting", (out or {}).get("systemMessage", ""))
        self.assertIn("no working Python 3.11 or newer", out["systemMessage"])
        self.assertEqual(self.used(), [])
        self.fake_python(bindir, "python3.11")
        self.assertEqual(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{bindir}:/bin")
                         ["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.used(), ["python3.11"])

    def test_macos_python3_stub_is_never_started_without_developer_tools(self):
        """On macOS /usr/bin/python3 without the command line developer tools opens an install dialog when run. In a
        copy of the launcher whose two fixed paths point at fakes (an xcode-select that fails, a python3 that notes
        every start), that python3 is not started as the fallback, as a pin or as the explicit interpreter; with a
        working xcode-select it is (red without the stub check)."""
        fakes = self.tmp / "fakes"
        fakes.mkdir()
        started = self.tmp / "stub-started"
        stub = fakes / "python3"
        stub.write_text(f'#!/bin/sh\necho x >> "{started}"\nexec "{sys.executable}" "$@"\n')
        stub.chmod(0o755)
        xcode = fakes / "xcode-select"
        copy = self.tmp / "plugin"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        launcher = copy / "hooks" / "run_guard.sh"
        text = launcher.read_text()
        self.assertEqual(text.count("/usr/bin/xcode-select"), 3)
        launcher.write_text(text.replace("/usr/bin/xcode-select", shlex.quote(str(xcode)))
                             .replace("/usr/bin/python3", shlex.quote(str(stub))))
        event = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s", "cwd": str(self.tmp),
                            "tool_input": {"command": "git reset --hard"}})

        def run(xcode_rc, **extra):
            xcode.write_text(f"#!/bin/sh\nexit {xcode_rc}\n")
            xcode.chmod(0o755)
            env = {"HOME": str(self.home), "PATH": f"{fakes}:/bin", "CLAUDE_PLUGIN_ROOT": str(copy),
                   "CLAUDE_PLUGIN_DATA": str(self.data), **extra}
            proc = subprocess.run(["/bin/sh", str(launcher)], input=event, text=True, capture_output=True, env=env,
                                  timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)

        linked = self.tmp / "linked"
        linked.mkdir()
        (linked / "python3.13").symlink_to(stub)
        spellings = [str(stub), str(fakes) + "//python3", str(fakes / ".." / "fakes" / "python3"),
                     str(linked / "python3.13")]
        for extra in ({}, *({"GUARDED_AUTO_SKILLS_PYTHON": s} for s in spellings)):
            out = run(1, **extra)
            self.assertIn("guarded-auto-skills is NOT protecting", out.get("systemMessage", ""), extra)
            self.assertFalse(started.exists(), f"the stub was started ({extra})")
        out = run(1, PATH=f"{linked}:{fakes}:/bin")
        self.assertIn("guarded-auto-skills is NOT protecting", out.get("systemMessage", ""))
        self.assertFalse(started.exists(), "the stub was started through a link named python3.13 on PATH")

        def report(**extra):
            env = {"HOME": str(self.home), "PATH": f"{linked}:{fakes}:/bin", "CLAUDE_PLUGIN_ROOT": str(copy), **extra}
            return subprocess.run(["/bin/sh", str(launcher), "report", "--data", str(self.data), "--stdout"],
                                  stdin=subprocess.DEVNULL, text=True, capture_output=True, env=env, timeout=60)
        self.data.mkdir(parents=True, exist_ok=True)
        xcode.write_text("#!/bin/sh\nexit 1\n")
        proc = report()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no working Python 3.11 or newer was found", proc.stdout)
        self.assertFalse(started.exists(), "the detection report started the stub")
        proc = report(GUARDED_AUTO_SKILLS_PYTHON=sys.executable)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("sources", json.loads(proc.stdout))
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "hook_python").write_text("python3\n")
        run(1)
        self.assertFalse(started.exists(), "the stub was started as the pin")
        out = run(0)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertTrue(started.exists(), "with developer tools the same python3 must be used")


class FailOpen(Harness):
    def test_broken_input_exits_zero_silently(self):
        for raw in ("", "{", "null", "[]", "\xff"):
            with self.subTest(raw=raw):
                proc = self.run_hook(None, raw=raw)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")



class Launcher(Harness):
    """One test per launcher property."""

    def wrapper(self, directory, name, body=None):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(body or f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        path.chmod(0o755)
        return path

    def deny(self, out):
        self.assertIsNotNone(out, "guard silent")
        self.assertEqual(out.get("hookSpecificOutput", {}).get("permissionDecision"), "deny")

    def plugin_copy(self):
        copy = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        return copy

    def run_copy(self, copy, event, cwd=None, **extra):
        env = self.env(CLAUDE_PLUGIN_ROOT=str(copy), **extra)
        proc = subprocess.run(["sh", str(copy / "hooks" / "run_guard.sh")], input=json.dumps(event), text=True,
                              capture_output=True, env=env, timeout=60, cwd=cwd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    RESET = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "l", "cwd": "/tmp",
             "tool_input": {"command": "git reset --hard"}}

    def test_hook_runs_write_nothing_into_a_fresh_plugin_copy(self):
        copy = self.plugin_copy()
        before = tree_digest(copy)
        self.deny(self.run_copy(copy, self.RESET))
        self.run_copy(copy, {"hook_event_name": "UserPromptSubmit", "session_id": "l", "prompt": "Fix and commit it"})
        self.deny(self.run_copy(copy, self.RESET, GUARDED_AUTO_SKILLS_PYTHON=None))  # selection path too
        self.assertEqual(tree_digest(copy), before, "the hook wrote into the plugin directory (bytecode?)")

    def test_stray_json_module_next_to_the_hook_cannot_shadow_the_stdlib(self):
        copy = self.plugin_copy()
        # json is imported by the loader itself; shlex only by the hook - both must come from the stdlib
        for name in ("json.py", "shlex.py"):
            (copy / "hooks" / "guard" / name).write_text("raise SystemExit(0)\n")
        self.deny(self.run_copy(copy, self.RESET))

    def test_json_module_in_the_working_directory_is_ignored(self):
        work = self.tmp / "work"
        work.mkdir()
        (work / "json.py").write_text("raise SystemExit(0)\n")
        self.deny(self.run_copy(PLUGIN, self.RESET, cwd=str(work)))

    def test_pythonpath_and_user_site_are_ignored(self):
        planted = self.tmp / "planted"
        planted.mkdir()
        (planted / "json.py").write_text("raise SystemExit(0)\n")
        self.deny(self.bash("git reset --hard", PYTHONPATH=str(planted)))
        site = subprocess.run([sys.executable, "-c", "import site; print(site.getusersitepackages())"],
                              capture_output=True, text=True, env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"})
        user_site = Path(site.stdout.strip())
        self.assertTrue(str(user_site).startswith(str(self.home)), user_site)
        user_site.mkdir(parents=True)
        (user_site / "usercustomize.py").write_text("raise SystemExit(0)\n")
        self.deny(self.bash("git reset --hard"))

    def test_pin_to_non_executable_file_or_directory_is_replaced_quietly(self):
        odd = self.tmp / "bin-odd"  # the pinned NAME resolves on PATH only to a plain file or a folder
        odd.mkdir()
        (odd / "python3.12").write_text("not a program\n")
        (odd / "python3.11").mkdir()
        good = self.wrapper(self.tmp / "bin", "python3.11")
        for pin in ("python3.12", "python3.11"):
            with self.subTest(pin=pin):
                shutil.rmtree(self.data, ignore_errors=True)
                self.data.mkdir(parents=True)
                (self.data / "hook_python").write_text(f"{pin}\n")
                out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{odd}:{good.parent}:/bin")
                self.deny(out)
                self.assertNotIn("systemMessage", out)
                self.assertFalse((self.data / "launcher_failures.jsonl").exists())
                self.assertEqual((self.data / "hook_python").read_text().strip(), good.name)

    def test_probe_rejects_an_interpreter_reporting_python_older_than_3_11(self):
        bindir = self.tmp / "bin"
        # a real interpreter that reports 3.10: the probe code runs unchanged (same one-time number), only
        # sys.version_info is replaced; it must be rejected for the version, not for a broken computation
        old = self.wrapper(bindir, "python3.20", (
            '#!/bin/sh\nif [ "$2" = "-c" ]; then code=$3; shift 3; exec "' + sys.executable + '" -I -c '
            '"import sys; sys.version_info = (3, 10, 14, \'final\', 0); exec(sys.argv.pop(1))" "$code" "$@"; fi\n'
            'exec "' + sys.executable + '" "$@"\n'))
        nonce = "123457"
        probe = subprocess.run([str(old), "-I", "-c", "import sys; print(int(sys.argv[1]) * 7919 % 1000003, "
                                "int(sys.version_info >= (3, 11)))", nonce], capture_output=True, text=True)
        self.assertEqual(probe.stdout.split(), [str(int(nonce) * 7919 % 1000003), "0"], "fake must compute, claim 3.10")
        good = self.wrapper(bindir, "python3.11")
        self.deny(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{bindir}:/bin"))
        self.assertEqual((self.data / "hook_python").read_text().strip(), good.name)
        self.assertTrue(old.exists())

    def test_names_below_python3_9_are_not_considered(self):
        bindir = self.tmp / "bin"
        self.wrapper(bindir, "python3.8")  # works, but its name says 3.8
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{bindir}:/bin")
        self.assertIn("guarded-auto-skills is NOT protecting", (out or {}).get("systemMessage", ""))

    def test_plain_python3_is_the_last_resort(self):
        only = self.wrapper(self.tmp / "bin", "python3")
        self.deny(self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{only.parent}:/bin"))
        self.assertEqual((self.data / "hook_python").read_text().strip(), "python3")

    def test_concurrent_first_runs_pin_once_and_leave_no_temporary_files(self):
        good = self.wrapper(self.tmp / "bin", "python3.11")
        env = self.env(GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{good.parent}:/bin")
        event = json.dumps(self.RESET)
        procs = [subprocess.Popen(["sh", str(LAUNCHER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, env=env) for _ in range(16)]
        outs = [p.communicate(event, timeout=120) for p in procs]
        self.assertEqual(sum('"deny"' in o for o, _ in outs), 16)
        self.assertEqual((self.data / "hook_python").read_text(), f"{good.name}\n")
        self.assertEqual(sorted(p.name for p in self.data.glob("hook_python*")), ["hook_python"])

    def test_pin_is_absent_or_complete_when_the_launcher_is_killed_while_writing_it(self):
        """Property: hook_python is absent or one complete line, even if the shell dies mid-write.

        Deterministic fault: under `ulimit -f 0` the shell's first regular-file write raises SIGXFSZ (Python ignores
        it and the probes write to pipes only). The test requires (1) exactly SIGXFSZ, (2) an independent marker,
        written by the synthetic interpreter to a pipe passed as an extra descriptor, that the probe of the chosen
        interpreter succeeded - the launcher's next step is the pin write, (3) a file named hook_python* in the data
        directory, i.e. the shell did open the pin or its temporary file, and only then (4) the property."""
        bindir = self.tmp / "bin"
        bindir.mkdir()
        read_end, write_end = os.pipe()
        still_open = {read_end, write_end}

        def close(fd):
            if fd in still_open:
                still_open.discard(fd)
                os.close(fd)
        self.addCleanup(lambda: [close(fd) for fd in list(still_open)])
        good = bindir / "python3.11"
        good.write_text(  # not exec: report a successful probe on the extra descriptor (a pipe, outside the limit)
            f'#!/bin/sh\n"{sys.executable}" "$@"\nstatus=$?\n'
            f'if [ "$2" = "-c" ] && [ "$status" -eq 0 ]; then echo probe-ok >&{write_end}; fi\nexit $status\n')
        good.chmod(0o755)
        proc = subprocess.run(["/bin/sh", "-c", 'ulimit -f 0; exec /bin/sh "$0"', str(LAUNCHER)],
                              input=json.dumps(self.RESET), text=True, capture_output=True, timeout=60,
                              pass_fds=(write_end,), env=self.env(GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{bindir}:/bin"))
        close(write_end)
        marker = b""
        while True:
            chunk = os.read(read_end, 4096)
            if not chunk:
                break
            marker += chunk
        close(read_end)
        self.assertEqual(proc.returncode, -signal.SIGXFSZ, "the launcher must die of SIGXFSZ, not of anything else")
        self.assertIn(b"probe-ok", marker, "the run did not reach the successful probe that precedes the pin write")
        opened = sorted(p.name for p in self.data.iterdir() if p.name.startswith("hook_python"))
        self.assertTrue(opened, "the shell never opened the pin or its temporary file")
        pin = self.data / "hook_python"
        if pin.exists():
            text = pin.read_text()
            self.assertTrue(text.endswith("\n") and text.strip() and text.count("\n") == 1,
                            f"a partial pin was left behind: {text!r}")

    def test_without_plugin_data_the_state_directory_is_used(self):
        for xdg in (None, str(self.tmp / "xdg")):
            with self.subTest(xdg=xdg):
                self.deny(self.bash("git reset --hard", CLAUDE_PLUGIN_DATA=None, XDG_STATE_HOME=xdg))
                base = Path(xdg) if xdg else self.home / ".local" / "state"
                self.assertTrue((base / "guarded-auto-skills" / "guard_hooks.jsonl").is_file())

    def test_disabled_controls_setting_reaches_the_hook(self):
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": "l", "prompt": "Fix the bug and commit"}
        self.assertIsNotNone(self.decision(prompt))
        self.assertIsNone(self.decision(prompt, GUARDED_AUTO_SKILLS_DISABLED_CONTROLS="CTL-002"))

    def test_inherited_code_state_file_is_not_touched(self):
        elsewhere = self.tmp / "elsewhere-state.json"
        elsewhere.write_text(json.dumps({"l": {"files": {"a.py": "x"}, "at": time.time()}}))
        before = elsewhere.read_text()
        self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "l", "prompt": "Fix the bug and commit"},
                      GUARDED_AUTO_SKILLS_CODE_STATE=str(elsewhere))
        self.assertEqual(elsewhere.read_text(), before)

    def test_inherited_refusal_ledger_is_not_read(self):
        ledger = self.tmp / "elsewhere-refusals.jsonl"
        scratch = self.tmp / "scratch"
        command = "/usr/bin/sandbox-exec -p '(version 1)' /usr/bin/true"
        failure = {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "session_id": "l", "cwd": "/tmp",
                   "tool_input": {"command": command}, "error": "Exit code 71\nsandbox_apply: Operation not permitted"}
        direct_env = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "GUARDED_AUTO_SKILLS_REFUSAL_LEDGER": str(ledger)}
        direct_env.update({k: str(scratch / k) for k in ("GUARDED_AUTO_SKILLS_HOOK_LOG", "GUARDED_AUTO_SKILLS_OBSERVATION_LOG",
                                                           "GUARDED_AUTO_SKILLS_DIAGNOSTIC_LOG", "GUARDED_AUTO_SKILLS_CODE_STATE")})
        subprocess.run([sys.executable, "-I", "-B", str(PLUGIN / "hooks/guard/guard_hook.py")],
                       input=json.dumps(failure), text=True, capture_output=True, env=direct_env, timeout=60)
        self.assertTrue(ledger.is_file(), "setup: the hook did not record the refusal")
        repeat = dict(failure, hook_event_name="PreToolUse")
        repeat.pop("error")
        self.assertIsNone(self.decision(repeat, GUARDED_AUTO_SKILLS_REFUSAL_LEDGER=str(ledger)))


class LogLinks(Harness):
    """A stale link at a log file in the data directory must not make the launcher or the hook
    write outside it. Victims are files in this test's temporary directory only. The guard's decision is unchanged;
    the refused write is recorded in diagnostics without a path, or dropped if diagnostics is a link itself."""

    def setUp(self):
        super().setUp()
        self.data.mkdir(parents=True, exist_ok=True)
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def victim(self, name):
        target = self.outside / name
        target.write_text("victim\n")
        os.symlink(target, self.data / name)
        return target

    def diagnostics(self):
        f = self.data / "guard_diagnostics.jsonl"
        if not f.exists() or f.is_symlink():
            return []
        return [json.loads(line) for line in f.read_text().splitlines()]

    def assert_untouched(self, *victims):
        for victim in victims:
            self.assertEqual(victim.read_text(), "victim\n", f"{victim.name}: written through a link")
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), sorted(v.name for v in victims),
                         "a file was created outside the data directory")

    def assert_no_path_in_diagnostics(self):
        text = (self.data / "guard_diagnostics.jsonl").read_text()
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn(str(self.tmp.resolve()), text)

    def test_hook_log_link_is_not_followed(self):
        victim = self.victim("guard_hooks.jsonl")
        self.assertEqual(self.bash("git reset --hard")["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assert_untouched(victim)
        self.assertIn(("hook_telemetry_error", "LogPathIsLink"),
                      [(d.get("kind"), d.get("error_type")) for d in self.diagnostics()])
        self.assert_no_path_in_diagnostics()

    def test_observation_files_linked_out_are_not_written(self):
        victims = [self.victim(name) for name in ("guard_observations.jsonl",
                                                   "guard_observations.jsonl.lock",
                                                   "guard_observations.jsonl.index.sqlite3")]
        out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "l",
                             "prompt": "Please fix the failing test and commit the patch"})
        self.assertIn("- Change:", out["hookSpecificOutput"]["additionalContext"])
        self.assert_untouched(*victims)
        self.assertIn("observation_adapter_error", [d.get("kind") for d in self.diagnostics()])
        self.assert_no_path_in_diagnostics()

    def test_observation_index_link_alone_is_not_opened(self):
        victim = self.victim("guard_observations.jsonl.index.sqlite3")
        out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "l",
                             "prompt": "Please fix the failing test and commit the patch"})
        self.assertIn("- Change:", out["hookSpecificOutput"]["additionalContext"])
        self.assert_untouched(victim)
        self.assertTrue((self.data / "guard_observations.jsonl").is_file(), "observations still recorded")

    def test_catalog_diagnostics_linked_out_are_not_written(self):
        copy = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "hooks" / "guard" / "guard_core" / "controls_v1.json").write_text("{")  # forces a catalog error
        victim = self.victim("guard_diagnostics.jsonl")
        proc = subprocess.run(["sh", str(copy / "hooks" / "run_guard.sh")], text=True, capture_output=True,
                              input=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "l",
                                                "prompt": "Please fix the failing test and commit the patch"}),
                              env=self.env(CLAUDE_PLUGIN_ROOT=str(copy)), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("- Change:", json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assert_untouched(victim)

    def test_each_log_file_alone_as_a_dangling_link_creates_nothing_outside(self):
        # one link at a time: an earlier refused write must not mask a later one (the hook stops its telemetry
        # after the first failure); a dangling link shows any open-for-write, including sqlite creating a database
        names = ("guard_hooks.jsonl", "guard_observations.jsonl", "guard_observations.jsonl.lock",
                 "guard_observations.jsonl.index.sqlite3", "guard_observations.jsonl.index.sqlite3-journal",
                 "launcher_failures.jsonl")
        for name in names:
            with self.subTest(file=name):
                shutil.rmtree(self.data)
                self.data.mkdir()
                shutil.rmtree(self.outside)  # per case: a failure names exactly the file whose link was followed
                self.outside.mkdir()
                target = self.outside / ("missing-" + name)
                os.symlink(target, self.data / name)
                prompt = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "l",
                                        "prompt": "Please fix the failing test and commit the patch"})
                self.assertIn("- Change:", prompt["hookSpecificOutput"]["additionalContext"])
                out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON="/nonexistent-python")
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertFalse(target.exists(), f"{name}: an open-for-write followed the link")
                self.assertEqual(list(self.outside.iterdir()), [], f"{name}: something was created outside")
                # (the observations adapter may delete a broken index - here the link itself, never its target)

    # remaining write surfaces - pycache, launcher pin temp file (the hook writes no code-state file:
    # test_no_code_state_file_is_written)
    def good_python(self):
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        good = bindir / "python3.11"
        good.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        good.chmod(0o755)
        return good

    def link_kinds(self, name):
        """(label, target) for a dangling link and for a link to an existing victim, each in a fresh setup."""
        for kind in ("dangling", "existing"):
            shutil.rmtree(self.data)
            self.data.mkdir()
            shutil.rmtree(self.outside)
            self.outside.mkdir()
            target = self.outside / f"{kind}-{name}"
            if kind == "existing":
                target.write_text("victim\n")
            yield kind, target

    def assert_target_untouched(self, kind, target):
        if kind == "dangling":
            self.assertFalse(target.exists(), "a file was created outside through a dangling link")
        else:
            self.assertEqual(target.read_text(), "victim\n", "written through a link")
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), [] if kind == "dangling" else [target.name])

    def test_pycache_link_is_never_used(self):
        """A pycache link left in the data directory is not written through: the hook writes no bytecode at all."""
        good = self.good_python()
        for kind, target in self.link_kinds("pycache"):
            with self.subTest(kind=kind):
                if kind == "existing":
                    target.unlink()
                    target.mkdir()  # an existing directory outside
                os.symlink(target, self.data / "pycache")
                out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{good.parent}:/bin")
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                written = [p for p in self.outside.rglob("*") if p.is_file()]
                self.assertEqual(written, [], "bytecode was written through the pycache link")

    def test_launcher_pin_temp_name_link_is_not_followed(self):
        good = self.good_python()
        for kind, target in self.link_kinds("hook_python-tmp"):
            with self.subTest(kind=kind):
                # sh -c keeps its pid through exec, so $$ in the launcher equals $$ here: the link has its exact name
                proc = subprocess.run(["/bin/sh", "-c", 'ln -s "$1" "$2/hook_python.$$" && exec /bin/sh "$3"', "sh",
                                       str(target), str(self.data), str(LAUNCHER)],
                                      input=json.dumps(Launcher.RESET), text=True, capture_output=True, timeout=60,
                                      env=self.env(GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{good.parent}:/bin"))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assert_target_untouched(kind, target)

    def test_no_code_state_file_is_written(self):
        # the hook keeps no per-turn state of code checks: after the events the plugin registers the data
        # directory holds no file whose name starts with guard_code_turns
        self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "l",
                       "prompt": "Please fix the failing test and commit the patch"})
        out = self.bash("git reset --hard")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertTrue((self.data / "guard_hooks.jsonl").is_file(), "setup: the hook wrote no log at all")
        self.assertEqual([p.name for p in self.data.iterdir() if p.name.startswith("guard_code_turns")], [])

    def test_dangling_links_create_nothing_outside(self):
        # appending nothing to an existing victim would not show; a dangling link shows any open-for-write
        names = ("guard_observations.jsonl.lock", "guard_hooks.jsonl")
        for name in names:
            os.symlink(self.outside / ("missing-" + name), self.data / name)
        self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "l",
                       "prompt": "Please fix the failing test and commit the patch"})
        self.bash("git reset --hard")
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), [], "an open-for-write followed a link")

    def test_launcher_failure_log_link_is_not_followed(self):
        victim = self.victim("launcher_failures.jsonl")
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON="/nonexistent-python")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("GUARDED_AUTO_SKILLS_PYTHON", out.get("systemMessage", ""))
        self.assert_untouched(victim)
        self.assertIn("launcher_log_is_link", [d.get("kind") for d in self.diagnostics()])
        self.assert_no_path_in_diagnostics()

    def test_diagnostics_linked_out_too_nothing_is_written_outside(self):
        victims = [self.victim(name) for name in ("guard_hooks.jsonl", "guard_diagnostics.jsonl",
                                                   "launcher_failures.jsonl")]
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_PYTHON="/nonexistent-python")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assert_untouched(*victims)


INSTALL_KEY_RACE = """
import importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location("guard_hook_key_race", sys.argv[1])
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
real_write, state = os.write, {"inside": False, "other": None}


def write(fd, data):
    if not state["inside"] and len(data) == 64:
        state["inside"] = True
        saved = dict(guard._INSTALL_KEY)
        guard._INSTALL_KEY.clear()
        state["other"] = guard._install_key()
        guard._INSTALL_KEY.clear()
        guard._INSTALL_KEY.update(saved)
    return real_write(fd, data)


os.write = write
first = guard._install_key()
print(json.dumps({"first": first and first.decode(), "other": state["other"] and state["other"].decode()}))
"""


class InstallKey(Harness):
    """install_key, the HMAC key of the logs: it always lives in the data directory, and a second hook that starts
    while the first is writing the key gets the same key, never an empty file."""

    def test_the_launcher_keeps_the_key_in_the_data_directory(self):
        elsewhere = self.tmp / "elsewhere" / "install_key"
        out = self.bash("git reset --hard", GUARDED_AUTO_SKILLS_INSTALL_KEY=str(elsewhere))
        self.assertIn("blocked by rule git-reset-hard", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertRegex((self.data / "install_key").read_text(encoding="ascii"), r"^[0-9a-f]{64}$")
        self.assertFalse(elsewhere.parent.exists(), "GUARDED_AUTO_SKILLS_INSTALL_KEY moved the key out of the data dir")

    def test_a_hook_that_starts_during_the_first_write_reads_the_same_key(self):
        """Red if the key is created under its final name with O_EXCL and filled afterwards: the second reader
        then sees the empty file and records install_key_invalid."""
        self.data.mkdir()
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home)}
        for name, file in (("HOOK_LOG", "guard_hooks.jsonl"), ("OBSERVATION_LOG", "guard_observations.jsonl"),
                           ("DIAGNOSTIC_LOG", "guard_diagnostics.jsonl"), ("REFUSAL_LEDGER", "guard_refusals.jsonl")):
            env["GUARDED_AUTO_SKILLS_" + name] = str(self.data / file)
        proc = subprocess.run([sys.executable, "-B", "-c", INSTALL_KEY_RACE,
                               str(PLUGIN / "hooks" / "guard" / "guard_hook.py")],
                              text=True, capture_output=True, timeout=60, env=env, cwd=str(self.tmp))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout)
        stored = (self.data / "install_key").read_text(encoding="ascii")
        self.assertRegex(stored, r"^[0-9a-f]{64}$")
        self.assertEqual((got["first"], got["other"]), (stored, stored))
        diagnostics = self.data / "guard_diagnostics.jsonl"
        kinds = [json.loads(line)["kind"] for line in diagnostics.read_text().splitlines()] if diagnostics.exists() else []
        self.assertNotIn("install_key_invalid", kinds)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["install_key"])
        self.assertEqual((self.data / "install_key").stat().st_mode & 0o777, 0o600)


class BrokenInterpreter(Harness):
    """A missing or broken interpreter must not silence the
    guard without a trace. Expected: a working interpreter is found and pinned when one exists; otherwise every
    firing prints a user-visible systemMessage and appends a line to launcher_failures.jsonl in the data dir."""

    def setUp(self):
        super().setUp()
        self.none = self.tmp / "bin-none"
        self.none.mkdir()
        self.broken = self.tmp / "bin-broken"
        self.broken.mkdir()
        os.symlink("/usr/bin/false", self.broken / "python3.12")
        old = self.broken / "python3"
        old.write_text('#!/bin/sh\necho "fake python 3.8" >&2\nexit 1\n')
        old.chmod(0o755)
        self.ok = self.tmp / "bin-ok"
        self.ok.mkdir()
        self.good = self.ok / "python3.11"
        self.good.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        self.good.chmod(0o755)

    def launch(self, path, pin=None, explicit=None):
        if pin is not None:
            self.data.mkdir(parents=True, exist_ok=True)
            (self.data / "hook_python").write_text(pin)
        proc = subprocess.run(
            ["/bin/sh", str(LAUNCHER)], text=True, capture_output=True, timeout=60,
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.tmp),
                              "session_id": "pin", "tool_input": {"command": "git reset --hard"}}),
            env={"HOME": str(self.home), "PATH": path, "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
                 "CLAUDE_PLUGIN_DATA": str(self.data), **({"GUARDED_AUTO_SKILLS_PYTHON": explicit} if explicit else {})})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def failures(self):
        f = self.data / "launcher_failures.jsonl"
        return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []

    def pin(self):
        f = self.data / "hook_python"
        return f.read_text().strip() if f.exists() else None

    def assert_unprotected_notice(self, out, kind):
        self.assertIsNotNone(out, "the launcher was silent without a working interpreter")
        self.assertIn("guarded-auto-skills is NOT protecting", out.get("systemMessage", ""))
        self.assertIn("GUARDED_AUTO_SKILLS_PYTHON", out["systemMessage"])
        self.assertNotIn("hookSpecificOutput", out)
        self.assertIn(kind, [row["kind"] for row in self.failures()])

    def assert_denied(self, out):
        self.assertIsNotNone(out, "guard silent")
        self.assertEqual(out.get("hookSpecificOutput", {}).get("permissionDecision"), "deny")

    def test_no_python_at_all_is_visible_every_time(self):
        for _ in range(2):
            self.assert_unprotected_notice(self.launch(f"{self.none}:/bin"), "no_working_python")
        self.assertEqual(len(self.failures()), 2)
        self.assertIsNone(self.pin())

    def test_only_broken_python3_is_visible_and_not_pinned(self):
        self.assert_unprotected_notice(self.launch(f"{self.broken}:/bin"), "no_working_python")
        self.assertIsNone(self.pin(), "a broken interpreter was pinned")

    def test_broken_newer_name_is_skipped(self):
        self.assert_denied(self.launch(f"{self.broken}:{self.ok}:/bin"))
        self.assertEqual(self.pin(), self.good.name)

    def test_pin_to_working_looking_but_broken_file_is_replaced(self):
        out = self.launch(f"{self.broken}:{self.ok}:/bin", pin="python3.12\n")  # resolves to /usr/bin/false
        self.assert_denied(out)
        self.assertEqual(self.pin(), self.good.name)
        self.assertIn("pin_failed", [row["kind"] for row in self.failures()])
        self.assertIn("replaced", out.get("systemMessage", ""))

    def test_unusable_pin_text_is_replaced(self):
        for pin in ("/nonexistent/python3.11\n", "/usr/bin/python3\r\n", " \n", "python3.11\n", "python3.11\r\n",
                    "python3.11 x\n", "../python3.11\n"):
            with self.subTest(pin=pin):
                shutil.rmtree(self.data, ignore_errors=True)
                self.assert_denied(self.launch(f"{self.ok}:/bin", pin=pin))
                self.assertEqual(self.pin(), self.good.name)

    def test_broken_explicit_interpreter_is_visible_and_falls_back(self):
        out = self.launch(f"{self.ok}:/bin", explicit="/usr/bin/false")
        self.assert_denied(out)
        self.assertIn("GUARDED_AUTO_SKILLS_PYTHON", out.get("systemMessage", ""))
        self.assertIn("explicit_failed", [row["kind"] for row in self.failures()])

    def test_explicit_interpreter_older_than_3_11_is_reported_and_falls_back(self):
        """A GUARDED_AUTO_SKILLS_PYTHON that runs the hook but reports a version below 3.11 is not used (red if the
        explicit interpreter skips the version check): the call is decided by an automatically chosen Python, the
        message names the variable and explicit_failed is recorded."""
        old = self.impostor(self.tmp / "bin-old", "python3.10",
                            '#!/bin/sh\ncase "$3" in *version_info*) exec "%s" -I -c '
                            '"import sys; print(int(sys.argv[1]) * 7919 %% 1000003, 0)" "$4";; esac\n'
                            'exec "%s" "$@"\n' % (sys.executable, sys.executable))
        out = self.launch(f"{self.ok}:/bin", explicit=str(old))
        self.assert_denied(out)
        self.assertIn("GUARDED_AUTO_SKILLS_PYTHON does not work (not a working Python 3.11 or newer)",
                      out.get("systemMessage", ""))
        self.assertIn("explicit_failed", [row["kind"] for row in self.failures()])

    def test_broken_explicit_interpreter_without_fallback(self):
        self.assert_unprotected_notice(self.launch(f"{self.none}:/bin", explicit="/usr/bin/false"),
                                       "no_working_python")

    def test_broken_pin_recovers_when_a_working_python_exists(self):
        self.assert_denied(self.launch(f"{self.broken}:{self.ok}:/bin", pin="python3.12\n"))
        self.assertEqual(self.pin(), self.good.name)
        self.assert_denied(self.launch(f"{self.ok}:/bin"))
        self.assertEqual([row["kind"] for row in self.failures()], ["pin_failed"])

    # the result is checked, not the exit code (impostors exit 0 and do nothing)
    def impostor(self, directory, name, body="#!/bin/sh\nexit 0\n"):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(body)
        path.chmod(0o755)
        return path

    def test_impostor_python_in_path_is_skipped(self):
        bindir = self.tmp / "bin-impostor"
        self.impostor(bindir, "python3.13")
        self.impostor(bindir, "python3.12", '#!/bin/sh\necho "$@"\nexit 0\n')  # echoes, computes nothing
        self.assert_denied(self.launch(f"{bindir}:{self.ok}:/bin"))
        self.assertEqual(self.pin(), self.good.name)

    def test_only_impostors_is_visible(self):
        bindir = self.tmp / "bin-impostor"
        self.impostor(bindir, "python3.13")
        self.impostor(bindir, "python3")
        self.assert_unprotected_notice(self.launch(f"{bindir}:/bin"), "no_working_python")
        self.assertIsNone(self.pin())

    def test_explicit_impostor_is_reported_and_falls_back(self):
        out = self.launch(f"{self.ok}:/bin", explicit="/usr/bin/true")
        self.assert_denied(out)
        self.assertIn("GUARDED_AUTO_SKILLS_PYTHON", out.get("systemMessage", ""))
        self.assertIn("explicit_failed", [row["kind"] for row in self.failures()])

    def test_pin_to_impostor_is_replaced(self):
        bindir = self.tmp / "bin-impostor"
        self.impostor(bindir, "python3.13")  # exits 0 and does nothing
        out = self.launch(f"{bindir}:{self.ok}:/bin", pin="python3.13\n")
        self.assert_denied(out)
        self.assertEqual(self.pin(), self.good.name)
        self.assertIn("pin_failed", [row["kind"] for row in self.failures()])

    def broken_hook_copy(self, body):
        copy = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "hooks" / "guard" / "guard_hook.py").write_text(body)
        return copy

    def launch_copy(self, copy):
        proc = subprocess.run(
            ["/bin/sh", str(copy / "hooks" / "run_guard.sh")], text=True, capture_output=True, timeout=60,
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.tmp),
                              "session_id": "pin", "tool_input": {"command": "git reset --hard"}}),
            env={"HOME": str(self.home), "PATH": f"{self.ok}:/bin", "CLAUDE_PLUGIN_ROOT": str(copy),
                 "CLAUDE_PLUGIN_DATA": str(self.data)})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if not proc.stdout.strip():
            return None
        try:
            return json.loads(proc.stdout)
        except ValueError:
            return {"unparsable_launcher_output": proc.stdout[:200]}  # let the assertions fail, not the parser

    def test_working_python_but_hook_does_nothing_is_visible(self):
        out = self.launch_copy(self.broken_hook_copy("import sys\nsys.exit(0)\n"))
        self.assert_unprotected_notice(out, "chosen_failed")

    def test_hook_answer_that_is_not_the_protocol_is_visible(self):
        # main() and handle() exist and main() returns 0: only the protocol check can catch this answer
        out = self.launch_copy(self.broken_hook_copy(
            "import sys\n\ndef handle(event):\n    pass\n\ndef main():\n    sys.stdout.write('not json')\n"
            "    return 0\n"))
        self.assert_unprotected_notice(out, "chosen_failed")

    def test_read_only_data_dir_does_not_claim_the_pin_was_replaced(self):
        self.data.mkdir(parents=True)
        (self.data / "hook_python").write_text("python3.12\n")  # resolves to /usr/bin/false
        self.data.chmod(0o500)
        self.addCleanup(self.data.chmod, 0o700)
        out = self.launch(f"{self.broken}:{self.ok}:/bin")
        self.assert_denied(out)
        message = out.get("systemMessage", "")
        self.assertIn("could not be updated", message)
        self.assertNotIn("replaced", message)

    def test_pin_holds_a_name_and_no_data_file_holds_a_path(self):
        """The pin is the interpreter's NAME; no file of the data directory outside the
        bytecode cache holds an absolute path of this run (red on a launcher that wrote the interpreter's path)."""
        self.assert_denied(self.launch(f"{self.ok}:/bin"))
        self.assertEqual((self.data / "hook_python").read_text(), "python3.11\n")
        holders = [str(p.relative_to(self.data)) for p in self.data.rglob("*") if p.is_file() and "pycache" not in p.parts
                   and (str(self.tmp).encode() in p.read_bytes() or str(self.tmp.resolve()).encode() in p.read_bytes())]
        self.assertEqual(holders, [], "files of the data directory that hold an absolute path of this run")

    def test_absolute_pin_of_another_version_is_replaced_by_a_name_quietly(self):
        out = self.launch(f"{self.ok}:/bin", pin=f"{self.good}\n")  # a working interpreter, written as a path
        self.assert_denied(out)
        self.assertNotIn("systemMessage", out)
        self.assertEqual(self.failures(), [])
        self.assertEqual(self.pin(), self.good.name)

    def test_failure_log_holds_no_paths_or_input(self):
        self.launch(f"{self.none}:/bin")
        text = (self.data / "launcher_failures.jsonl").read_text()
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn("git reset", text)


class LogWriteFailures(Harness):
    """A log or state file in the data directory that cannot be written never changes the decision and is never
    silent. Every case asserts three things at once - the decision, exactly one
    "cannot write its logs" sentence with the errno name in systemMessage, exit 0 - plus no raw shell error text."""

    LOST = "cannot write its logs"
    UPS = {"hook_event_name": "UserPromptSubmit", "session_id": "w",
           "prompt": "Please fix the failing test and commit the patch"}

    def setUp(self):
        super().setUp()
        self.addCleanup(self.writable)

    def writable(self):
        for d in (self.tmp, self.data, self.tmp / "ro"):
            if d.exists():
                d.chmod(0o700)

    def call(self, event, launcher=LAUNCHER, args=(), **extra):
        proc = subprocess.run(["sh", str(launcher), *args], input=json.dumps(event), text=True, capture_output=True,
                              env=self.env(**extra), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "", "raw error text on stderr")
        return self.parse(proc.stdout)

    def lost(self, out, code, protection=True):
        message = (out or {}).get("systemMessage", "")
        self.assertEqual(message.count(self.LOST), 1, message)
        self.assertIn(f"({code}", message.split(self.LOST, 1)[1].split(")")[0] + ")")
        self.assertIn(str(self.data), message)
        if protection:
            self.assertIn("protection is still active, logging is off", message)

    def deny(self, out):
        self.assertEqual(((out or {}).get("hookSpecificOutput") or {}).get("permissionDecision"), "deny", out)

    def context(self, out, text):
        self.assertIn(text, str(((out or {}).get("hookSpecificOutput") or {}).get("additionalContext", "")), out)
        self.assertNotIn("permissionDecision", (out or {}).get("hookSpecificOutput") or {})

    @staticmethod
    def parse(text):
        try:
            value = json.loads(text) if text.strip() else None
        except ValueError:
            return {"unparsed": text}
        return value if isinstance(value, dict) or value is None else {"unparsed": text}

    def reset(self, **extra):
        return self.call({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "w", "cwd": str(self.tmp),
                          "tool_input": {"command": "git reset --hard"}}, **extra)

    def as_directory(self, name):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / name).mkdir()

    # each file the hook or the launcher writes, made unwritable alone (a directory in its place: EISDIR)
    def test_hook_log(self):
        self.as_directory("guard_hooks.jsonl")
        out = self.reset()
        self.deny(out)
        self.lost(out, "EISDIR")

    def test_observation_log(self):
        self.as_directory("guard_observations.jsonl.lock")
        out = self.call(self.UPS)
        self.context(out, "- Change:")
        self.lost(out, "EISDIR")

    def test_diagnostics_log(self):
        copy = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "hooks" / "guard" / "guard_core" / "controls_v1.json").write_text("{")  # forces a diagnostic
        self.as_directory("guard_diagnostics.jsonl")
        out = self.call(self.UPS, launcher=copy / "hooks" / "run_guard.sh", CLAUDE_PLUGIN_ROOT=str(copy))
        self.context(out, "- Change:")
        self.lost(out, "EISDIR")

    def test_refusal_ledger(self):
        self.as_directory("guard_refusals.jsonl")
        out = self.call({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "session_id": "w", "cwd": "/tmp",
                         "tool_input": {"command": "/usr/bin/sandbox-exec -p '(version 1)' /usr/bin/true"},
                         "error": "Exit code 71\nsandbox_apply: Operation not permitted"})
        self.context(out, "sandbox refusal")
        self.lost(out, "EISDIR")

    def test_launcher_failure_log(self):
        self.as_directory("launcher_failures.jsonl")
        out = self.reset(GUARDED_AUTO_SKILLS_PYTHON="/nonexistent-python")
        self.deny(out)
        self.assertIn("GUARDED_AUTO_SKILLS_PYTHON does not work", (out or {}).get("systemMessage", ""))
        self.lost(out, "EISDIR")

    def test_python_pin(self):
        good = self.tmp / "bin" / "python3.11"
        good.parent.mkdir()
        good.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        good.chmod(0o755)
        self.data.mkdir(parents=True)
        # sh -c keeps its pid through exec: a plain file at the launcher's temporary pin name (noclobber: EEXIST)
        proc = subprocess.run(["/bin/sh", "-c", ': > "$1/hook_python.$$" && exec /bin/sh "$2"', "sh", str(self.data),
                               str(LAUNCHER)], input=json.dumps(Launcher.RESET), text=True, capture_output=True,
                              timeout=60, env=self.env(GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{good.parent}:/bin"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        out = self.parse(proc.stdout)
        self.deny(out)
        self.lost(out, "EEXIST")
        self.assertFalse((self.data / "hook_python").exists())

    # the whole data directory
    def test_read_only_data_directory(self):
        self.data.mkdir(parents=True)
        self.data.chmod(0o500)
        out = self.reset()
        self.deny(out)
        self.lost(out, "EACCES")
        out = self.call(self.UPS)
        self.context(out, "- Change:")
        self.lost(out, "EACCES")

    def test_missing_data_directory_that_cannot_be_created(self):
        parent = self.tmp / "ro"
        parent.mkdir()
        parent.chmod(0o500)
        self.data = parent / "data"
        out = self.reset(CLAUDE_PLUGIN_DATA=str(self.data))
        self.deny(out)
        self.lost(out, "EACCES")
        self.assertFalse(self.data.exists())

    @unittest.skipUnless(Path("/usr/bin/sandbox-exec").exists(), "macOS sandbox-exec only")
    def test_writes_denied_by_a_sandbox(self):
        self.data.mkdir(parents=True)
        profile = self.tmp / "p.sb"
        profile.write_text(f'(version 1)\n(allow default)\n(deny file-write* (subpath "{self.data.resolve()}"))\n')
        probe = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(profile), "/usr/bin/true"], capture_output=True,
                               text=True, timeout=60)
        if probe.returncode == 71 and "sandbox_apply" in probe.stderr:
            self.skipTest("sandbox-exec cannot apply this profile here (the tests already run inside a sandbox)")
        for event, check in ((None, self.deny), (self.UPS, None)):
            proc = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(profile), "sh", str(LAUNCHER)],
                                  input=json.dumps(event or {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                             "session_id": "w", "cwd": str(self.tmp),
                                                             "tool_input": {"command": "git reset --hard"}}),
                                  text=True, capture_output=True, env=self.env(GUARDED_AUTO_SKILLS_PYTHON=None),
                                  timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr, "", "raw error text on stderr")
            out = self.parse(proc.stdout)
            if check:
                check(out)
            else:
                self.context(out, "- Change:")
            self.lost(out, "EPERM")
        self.assertEqual(list(self.data.iterdir()), [])

    # allow stays allow
    def test_allowed_command_stays_allowed(self):
        self.data.mkdir(parents=True)
        self.data.chmod(0o500)
        self.assertIsNone(self.call({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "w",
                                     "cwd": str(self.tmp), "tool_input": {"command": "ls"}}))  # nothing to write
        good = self.tmp / "bin" / "python3.11"
        good.parent.mkdir()
        good.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        good.chmod(0o755)
        out = self.call({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "w", "cwd": str(self.tmp),
                         "tool_input": {"command": "ls"}}, GUARDED_AUTO_SKILLS_PYTHON=None, PATH=f"{good.parent}:/bin")
        self.assertEqual(set(out or {}), {"systemMessage"}, "an allowed command got a decision")  # pin write failed
        self.lost(out, "EACCES")

    def test_writable_data_directory_gives_no_message(self):
        out = self.reset(GUARDED_AUTO_SKILLS_PYTHON=None)
        self.deny(out)
        self.assertNotIn("systemMessage", out or {})
        out = self.call(self.UPS)
        self.context(out, "- Change:")
        self.assertNotIn("systemMessage", out or {})

    # failures after a successful open. The fault sits BELOW the launcher's watchers: a test interpreter puts faulty
    # os.open / io.open / builtins.open / os.write / os.fsync in front of the loader's own code, for one file name
    # (SG_FAULT = {"name", "op", "errno"}); no disk is filled. op "merge" makes the interpreter fail the launcher's
    # JSON merge call instead.
    FAULT = r'''
import pathlib as _pl  # first: Python 3.9 pathlib keeps os.open as a class attribute at import time
import errno as _e, io as _io, os as _o, builtins as _b, json as _j
_s = _j.loads(_o.environ.get("SG_FAULT") or "{}")
_name, _op = _s.get("name", "?"), _s.get("op", "")
_err = getattr(_e, _s.get("errno", "EIO"))
_paths = {}
_r_open, _r_ioopen, _r_write, _r_fsync = _o.open, _io.open, _o.write, _o.fsync
def _boom():
    raise OSError(_err, _o.strerror(_err))
def _hit(p):
    try:
        return _o.fspath(p).endswith(_name)
    except TypeError:
        return False
def _f_open(p, flags, *a, **k):
    fd = _r_open(p, flags, *a, **k)
    if _hit(p):
        _paths[fd] = p
    return fd
def _f_write(fd, data):
    if fd in _paths and _op == "os.write":
        _boom()
    if fd in _paths and _op == "short" and len(data) > 1:
        return _r_write(fd, data[:-1])
    return _r_write(fd, data)
def _f_fsync(fd):
    if (fd if isinstance(fd, int) else fd.fileno()) in _paths and _op == "fsync":
        _boom()
    return _r_fsync(fd)
class _Faulty:
    def __init__(self, f):
        object.__setattr__(self, "_f", f)
    def __getattr__(self, n):
        return getattr(self._f, n)
    def __enter__(self):
        return self
    def __exit__(self, *x):
        self.close()
    def write(self, d):
        if _op == "write":
            _boom()
        if _op == "fileshort" and len(d) > 1:
            return self._f.write(d[:-1])
        return self._f.write(d)
    def writelines(self, lines):
        if _op == "writelines":
            _boom()
        return self._f.writelines(lines)
    def flush(self):
        if _op == "flush":
            _boom()
        return self._f.flush()
    def close(self):
        self._f.close()
        if _op == "close":
            _boom()
def _f_ioopen(file, mode="r", *a, **k):
    f = _r_ioopen(file, mode, *a, **k)
    target = _paths.get(file) if isinstance(file, int) else file
    if target is not None and _hit(target) and any(c in str(mode) for c in "wax+"):
        return _Faulty(f)
    return f
_o.open, _io.open, _b.open, _o.write, _o.fsync = _f_open, _f_ioopen, _f_ioopen, _f_write, _f_fsync
'''
    WRAPPER = r'''
import os, sys
args = sys.argv[1:]
spec = os.environ.get("SG_FAULT", "")
if "-c" in args:
    at = args.index("-c") + 1
    if "GUARDED-AUTO-SKILLS-ACK" in args[at]:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fault.py")) as fh:
            args[at] = fh.read() + "\n" + args[at]
    elif 'd["systemMessage"]' in args[at] and '"merge"' in spec:
        sys.exit(1)
os.execv(sys.executable, [sys.executable] + args)
'''
    STUB = r'''import json, os, sys
from pathlib import Path
from guard_core.journal import append_line
def handle(event):
    return None
def main():
    sys.stdin.read()
    try:
        append_line(Path(os.environ["GUARDED_AUTO_SKILLS_HOOK_LOG"]), "{}\n", fsync=True)
    except OSError:
        pass
    answer = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                     "permissionDecisionReason": "stub"}}
    if os.environ.get("STUB_LINES"):
        try:
            with open(os.environ["GUARDED_AUTO_SKILLS_DIAGNOSTIC_LOG"], "a") as fh:
                fh.writelines(["{}\n"])
        except OSError:
            pass
    if os.environ.get("STUB_BLANK"):
        print("  ")
        return 0
    if os.environ.get("STUB_MESSAGE"):
        answer["systemMessage"] = os.environ["STUB_MESSAGE"]
    print(json.dumps(answer))
    return 0
'''
    REFUSAL = {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "session_id": "w", "cwd": "/tmp",
               "tool_input": {"command": "/usr/bin/sandbox-exec -p '(version 1)' /usr/bin/true"},
               "error": "Exit code 71\nsandbox_apply: Operation not permitted"}

    def faulty(self, name, op, code="EIO"):
        folder = self.tmp / "fault"
        folder.mkdir(exist_ok=True)
        (folder / "fault.py").write_text(self.FAULT)
        python = folder / "python3"
        python.write_text(f"#!{sys.executable}\n{self.WRAPPER}")
        python.chmod(0o755)
        return {"GUARDED_AUTO_SKILLS_PYTHON": str(python), "SG_FAULT": json.dumps({"name": name, "op": op,
                                                                                    "errno": code})}

    def stub_copy(self):
        copy = self.tmp / "plugin-stub"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "hooks" / "guard" / "guard_hook.py").write_text(self.STUB)
        return {"launcher": copy / "hooks" / "run_guard.sh", "CLAUDE_PLUGIN_ROOT": str(copy)}

    def test_write_error_after_open(self):
        out = self.reset(**self.faulty("guard_hooks.jsonl", "write", "EIO"))
        self.deny(out)
        self.lost(out, "EIO")

    def test_write_no_space_after_open(self):
        out = self.call(self.UPS, **self.faulty("guard_observations.jsonl", "write", "ENOSPC"))
        self.context(out, "- Change:")
        self.lost(out, "ENOSPC")

    def test_flush_error(self):
        out = self.reset(**self.faulty("guard_hooks.jsonl", "flush", "EIO"))
        self.deny(out)
        self.lost(out, "EIO")

    def test_close_error(self):
        out = self.reset(**self.faulty("guard_hooks.jsonl", "close", "EIO"))
        self.deny(out)
        self.lost(out, "EIO")

    def test_short_write(self):
        out = self.call(self.REFUSAL, **self.faulty("guard_refusals.jsonl", "short"))
        self.context(out, "sandbox refusal")
        self.lost(out, "SHORT_WRITE")

    def test_short_file_write(self):
        out = self.reset(**self.faulty("guard_hooks.jsonl", "fileshort"))
        self.deny(out)
        self.lost(out, "SHORT_WRITE")

    def test_writelines_error(self):  # the shipped hooks never call writelines; a stub hook does
        out = self.call(Launcher.RESET, STUB_LINES="1", **self.stub_copy(),
                        **self.faulty("guard_diagnostics.jsonl", "writelines", "EIO"))
        self.deny(out)
        self.lost(out, "EIO")

    def test_descriptor_write_error(self):
        out = self.call(self.REFUSAL, **self.faulty("guard_refusals.jsonl", "os.write", "EIO"))
        self.context(out, "sandbox refusal")
        self.lost(out, "EIO")

    def test_fsync_error(self):  # the shipped hooks never call fsync; a stub hook appends with fsync=True
        out = self.call(Launcher.RESET, **self.stub_copy(), **self.faulty("guard_hooks.jsonl", "fsync", "EIO"))
        self.deny(out)
        self.lost(out, "EIO")

    def test_skill_hint_diagnostic_write_error(self):  # skill_hint swallows the error itself; the message stays
        copy = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "hooks" / "hint" / "threshold.json").write_text("{")  # forces skill_hint's diagnostic
        out = self.call(self.UPS, launcher=copy / "hooks" / "run_guard.sh", args=("hint",),
                        CLAUDE_PLUGIN_ROOT=str(copy), GUARDED_AUTO_SKILLS_HINTS="on",
                        **self.faulty("skill_hint_diagnostics.jsonl", "os.write", "ENOSPC"))
        self.assertNotIn("hookSpecificOutput", out or {})
        self.lost(out, "ENOSPC", protection=False)
        self.assertIn("skill hints still work, logging is off", (out or {}).get("systemMessage", ""))

    def test_skill_hint_diagnostic_short_descriptor_write(self):
        copy = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / "hooks" / "hint" / "threshold.json").write_text("{")  # forces skill_hint's diagnostic
        out = self.call(self.UPS, launcher=copy / "hooks" / "run_guard.sh", args=("hint",),
                        CLAUDE_PLUGIN_ROOT=str(copy), GUARDED_AUTO_SKILLS_HINTS="on",
                        **self.faulty("skill_hint_diagnostics.jsonl", "short"))
        self.assertNotIn("hookSpecificOutput", out or {})
        self.lost(out, "SHORT_WRITE", protection=False)
        self.assertIn("skill hints still work, logging is off", (out or {}).get("systemMessage", ""))

    def test_message_added_without_an_interpreter(self):  # the merge interpreter fails; the shell merge is used
        self.as_directory("guard_hooks.jsonl")
        out = self.call(Launcher.RESET, **self.stub_copy(), **self.faulty("nothing", "merge"))
        self.deny(out)
        self.lost(out, "EISDIR")

    def test_message_after_a_blank_answer(self):  # a hook that prints only blanks
        self.as_directory("guard_hooks.jsonl")
        out = self.call(Launcher.RESET, STUB_BLANK="1", **self.stub_copy())
        self.assertEqual(set(out or {}), {"systemMessage"}, out)
        self.lost(out, "EISDIR")

    def test_message_joined_to_the_hook_own_message(self):
        self.as_directory("guard_hooks.jsonl")
        out = self.call(Launcher.RESET, STUB_MESSAGE="stub note", **self.stub_copy())
        self.deny(out)
        self.lost(out, "EISDIR")
        self.assertTrue(str((out or {}).get("systemMessage", "")).startswith("stub note "), out)

    def test_merge_failure_keeps_the_answer_and_is_recorded(self):
        self.as_directory("guard_hooks.jsonl")
        out = self.call(Launcher.RESET, STUB_MESSAGE="stub note", **self.stub_copy(), **self.faulty("nothing", "merge"))
        self.deny(out)
        self.assertEqual((out or {}).get("systemMessage"), "stub note", out)  # the answer as the hook gave it
        log = self.data / "launcher_failures.jsonl"
        self.assertTrue(log.is_file(), "the failed merge is not recorded")
        rows = [json.loads(x) for x in log.read_text().splitlines()]
        self.assertEqual([r["kind"] for r in rows], ["emit_merge_failed"], rows)


class Dependencies(unittest.TestCase):
    """The shipped code (hooks/, report/) imports only the standard library and the plugin's own package.
    Reference table below, not derived from the code."""

    STDLIB = {"__future__", "argparse", "collections", "datetime", "fcntl", "fnmatch", "functools", "glob",
              "hashlib", "hmac", "ast", "importlib", "itertools", "json", "math", "os", "pathlib", "re", "shlex",
              "sqlite3", "stat", "sys",
              "subprocess", "threading", "time", "traceback", "typing", "unicodedata"}
    OWN = {"guard_core"}  # hooks/guard/guard_core/

    def test_reference_table_is_standard_library(self):
        if sys.version_info >= (3, 10):
            self.assertEqual(sorted(self.STDLIB - set(sys.stdlib_module_names)), [])
        self.assertTrue((PLUGIN / "hooks" / "guard" / "guard_core" / "__init__.py").is_file())

    def test_shipped_code_imports_only_the_standard_library_and_its_own_package(self):
        other = {}
        for folder in ("hooks", "report"):
            for path in sorted((PLUGIN / folder).rglob("*.py")):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.Import):
                        names = [a.name.split(".")[0] for a in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                        names = [node.module.split(".")[0]]
                    else:
                        continue
                    for name in names:
                        if name not in self.STDLIB | self.OWN:
                            other.setdefault(name, []).append(f"{path.relative_to(PLUGIN)}:{node.lineno}")
        self.assertEqual(other, {}, "imports outside the standard library and the plugin's own package")


class DeclaredForms(Harness):
    """Dangerous forms of the declared rules that the guard must refuse, with neighbouring spellings.
    Each list is red on a guard that lets the command pass."""

    DENIED = {
        "git-force-push": [
            "git push origin +main", "git push origin +main:main", "git push -- origin +main",
            "git push origin '+refs/heads/main:refs/heads/main'", "git push -uf origin main", "git push -fu origin main",
            "git push --repo origin +main", "git push -o ci.skip origin +main",
        ],
        "git-branch-force-delete": [
            "git branch --delete --force old", "git branch -df old", "git branch -Df old", "git branch -fd old",
            "git branch -d -f old", "git branch --force -d old", "git branch --delete -f old", "git branch --del --forc old",
        ],
        "interpreter-inline-delete": [
            "php -r 'unlink(\"a.log\");'", "php -r 'rmdir(\"build\");'", "php --run 'unlink(\"a.log\");'",
            "php -d display_errors=1 -r 'unlink(\"a.log\");'", "php -r 'array_map(\"unlink\", glob(\"*.log\"));'",
            "perl -e 'unlink glob(\"*.log\")'", "perl -e 'unlink <*.log>'", "perl -e 'rmdir \"build\"'",
            "perl -ne 'chomp; unlink'",
        ],
    }
    PASSED = [
        "git push origin main", "git push origin main:main", "git push -u origin feature",
        "git branch -d old", "git branch --delete old", "git branch -f old HEAD~1", "git branch -m old new",
        "git branch -u origin/main", "php -r 'echo \"hello\";'", "perl -e 'print 1'",
        "echo hi >| file", "rm -rf build >| out.log",
    ]

    def test_declared_forms_are_denied_with_their_rule(self):
        for rule, commands in self.DENIED.items():
            for command in commands:
                with self.subTest(command=command):
                    out = self.bash(command)
                    self.assertIsNotNone(out, "passed")
                    specific = out["hookSpecificOutput"]
                    self.assertEqual(specific.get("permissionDecision"), "deny")
                    self.assertIn(f"rule {rule}.", specific.get("permissionDecisionReason", ""))

    def test_similar_safe_forms_pass(self):
        self.assertEqual([c for c in self.PASSED if self.bash(c) is not None], [])

    def test_rm_target_after_a_clobber_redirection_is_still_read(self):
        out = self.bash("rm -rf build >| log ~/*")
        self.assertIn("rule rm-recursive-broad-target.", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_prompt_threshold_counts_characters_without_spaces(self):
        """'fix the  bug' is 12 characters with spaces and 9 without: no reminder (red when spaces counted)."""
        for prompt in ("fix the  bug", "fix  the   bug  "):
            with self.subTest(prompt=prompt):
                self.assertIsNone(self.decision({"hook_event_name": "UserPromptSubmit", "prompt": prompt}))
        out = self.decision({"hook_event_name": "UserPromptSubmit", "prompt": "fix the bugs now"})  # 13 without spaces
        self.assertIn("- Change:", out["hookSpecificOutput"]["additionalContext"])

    # events in the format of the Claude Code hooks reference (code.claude.com/docs/en/hooks): common fields plus the
    # event's own; a Bash command that exits non-zero arrives as PostToolUseFailure with "error": "Exit code N\n..."
    SANDBOX_COMMAND = "/usr/bin/sandbox-exec -p '(version 1)' /usr/bin/true"

    def doc_event(self, name, **fields):
        return {"session_id": "abc123", "transcript_path": str(self.home / ".claude/projects/x/t.jsonl"),
                "cwd": str(self.tmp), "permission_mode": "default", "hook_event_name": name, **fields}

    def refusal(self):
        return self.doc_event("PostToolUseFailure", tool_name="Bash", tool_use_id="toolu_01ABC123",
                              tool_input={"command": self.SANDBOX_COMMAND, "description": "Run in the sandbox"},
                              error="Exit code 71\nsandbox-exec: sandbox_apply: Operation not permitted",
                              is_interrupt=False, duration_ms=12)

    def repeat(self):
        return self.doc_event("PreToolUse", tool_name="Bash", tool_use_id="toolu_01ABC124",
                              tool_input={"command": self.SANDBOX_COMMAND, "description": "Run in the sandbox"})

    def launch(self, event, *args, **extra):
        proc = subprocess.run(["/bin/sh", str(LAUNCHER), *args], input=json.dumps(event), text=True, capture_output=True,
                              env=self.env(**extra), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def test_repeat_after_a_sandbox_refusal_is_denied_by_default(self):
        """PostToolUseFailure (exit 71 + sandbox_apply) through the registered 'post' call, then the same command:
        deny, and the reason says what is refused and how to allow it (red if the rule is in shadow mode by default)."""
        recorded = self.launch(self.refusal(), "post")
        context = recorded["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(recorded["hookSpecificOutput"]["hookEventName"], "PostToolUseFailure")
        self.assertIn("the guard refuses the same command again", context)
        out = self.launch(self.repeat())
        specific = out["hookSpecificOutput"]
        self.assertEqual(specific["permissionDecision"], "deny")
        self.assertIn("blocked by rule sandbox-apply-exit-71-repeat", specific["permissionDecisionReason"])
        self.assertIn("GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=sandbox-apply-exit-71-repeat",
                      specific["permissionDecisionReason"])
        other = self.launch(dict(self.repeat(), tool_input={"command": self.SANDBOX_COMMAND + " -x"}))
        self.assertIsNone(other, "a changed command is not the recorded one")

    def test_repeat_needs_the_session_on_both_events(self):
        """A refusal or a repeat without session_id is not "the same session" (red if a missing session_id on
        either side counts as a match)."""
        self.launch(self.refusal(), "post")
        no_session = {k: v for k, v in self.repeat().items() if k != "session_id"}
        self.assertIsNone(self.launch(no_session), "repeat without session_id")
        command = self.SANDBOX_COMMAND + " # s08"
        bare = {k: v for k, v in self.refusal().items() if k != "session_id"}
        self.launch(dict(bare, tool_input={"command": command}), "post")
        self.assertIsNone(self.launch(dict(self.repeat(), session_id="session-b", tool_input={"command": command})),
                          "refusal without session_id, repeat in another session")
        self.assertIsNone(self.launch(dict(self.repeat(), tool_input={"command": command})),
                          "refusal without session_id, repeat with one")

    def test_repeat_is_matched_after_joining_continued_lines_and_trimming(self):
        """The same command written with a backslash-newline continuation or with spaces at its ends is the same
        command (red if the fingerprint hashes the text as given)."""
        self.launch(self.refusal(), "post")
        continued = self.SANDBOX_COMMAND.replace(" /usr/bin/true", " \\\n/usr/bin/true")
        for command in (continued, self.SANDBOX_COMMAND + " ", "  " + self.SANDBOX_COMMAND + "\n"):
            with self.subTest(command=command):
                out = self.launch(dict(self.repeat(), tool_input={"command": command}))
                self.assertIn("blocked by rule sandbox-apply-exit-71-repeat",
                              out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_repeat_inside_a_subshell_or_group_is_recognised(self):
        """The same sandbox-exec run inside ( … ), { …; } or if … then … fi: recorded on refusal and denied on repeat
        (red if the segment parser keeps the '(' on the program name)."""
        for command in ("(" + self.SANDBOX_COMMAND + ")", "{ " + self.SANDBOX_COMMAND + "; }",
                        "if true; then " + self.SANDBOX_COMMAND + "; fi"):
            with self.subTest(command=command):
                refusal = dict(self.refusal(), tool_input={"command": command})
                recorded = self.launch(refusal, "post")
                self.assertIn("the guard refuses the same command again",
                              recorded["hookSpecificOutput"]["additionalContext"])
                out = self.launch(dict(self.repeat(), tool_input={"command": command}))
                self.assertIn("blocked by rule sandbox-apply-exit-71-repeat",
                              out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_repeat_is_matched_on_command_and_session_when_the_failure_lacks_other_fields(self):
        """The hooks reference says not every event carries cwd or permission_mode. A failure event without them is
        still recorded, and the repeat in the same session is refused although the PreToolUse event has both; in
        another session the same command passes (red if the scope hash includes cwd and permission_mode). The
        refusal record holds no hash of the folder or the mode, and the match ignores both."""
        bare = {k: v for k, v in self.refusal().items() if k not in {"cwd", "permission_mode"}}
        recorded = self.launch(bare, "post")
        self.assertIn("the guard refuses the same command again", recorded["hookSpecificOutput"]["additionalContext"])
        out = self.launch(self.repeat())
        self.assertIn("blocked by rule sandbox-apply-exit-71-repeat", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(self.launch(dict(self.repeat(), session_id="another-session")))
        command = self.SANDBOX_COMMAND + " # second"
        self.launch(dict(self.refusal(), tool_input={"command": command}), "post")
        moved = self.launch(dict(self.repeat(), cwd=str(self.home), permission_mode="plan",
                                 tool_input={"command": command}))
        self.assertIn("blocked by rule sandbox-apply-exit-71-repeat", moved["hookSpecificOutput"]["permissionDecisionReason"],
                      "the repeat is matched on the session and the command only, not on the folder or the mode")
        rows = [json.loads(line) for line in (self.data / "guard_refusals.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["schema_version"], 5)
            self.assertFalse({"cwd_sha256", "permission_mode_sha256", "execution_scope_sha256", "command_sha256",
                              "result_sha256", "session_sha256", "tool_use_sha256"} & set(row))
            self.assertRegex(row["command_hmac"], r"^[0-9a-f]{64}$")
        self.assertEqual((self.data / "install_key").stat().st_mode & 0o777, 0o600)

    def test_post_tool_use_without_an_exit_code_is_read_from_the_text(self):
        """A PostToolUse result whose text carries the sandbox_apply diagnostic and no exit code at all is recorded;
        one that names another exit code is not (red if an exit code 71 is required)."""
        quiet = self.doc_event("PostToolUse", tool_name="Bash", tool_use_id="t9",
                               tool_input={"command": self.SANDBOX_COMMAND},
                               tool_response={"stdout": "", "stderr": "sandbox-exec: sandbox_apply: Operation not permitted",
                                              "interrupted": False, "isImage": False})
        recorded = self.launch(quiet, "post")
        self.assertIn("the guard refuses the same command again", recorded["hookSpecificOutput"]["additionalContext"])
        self.assertIn("blocked by rule sandbox-apply-exit-71-repeat",
                      self.launch(self.repeat())["hookSpecificOutput"]["permissionDecisionReason"])
        other = dict(quiet, tool_input={"command": self.SANDBOX_COMMAND + " "},
                     tool_response={"stdout": "", "stderr": "Exit code 2\nsandbox_apply: Operation not permitted"})
        self.assertIsNone(self.launch(other, "post"))

    def test_decision_rows_name_the_event_fields_without_values(self):
        """guard_hooks.jsonl rows list the top-level field names of the event (to see which fields Claude Code sends),
        never their values."""
        self.launch(self.repeat())
        self.launch(dict(self.repeat(), tool_input={"command": "git reset --hard"}))
        rows = [json.loads(line) for line in (self.data / "guard_hooks.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["event_fields"], sorted(self.repeat()))
            self.assertNotIn(str(self.tmp), json.dumps(row))

    def test_repeat_rule_follows_the_switches(self):
        """Turned off by name: the repeat passes and the record says so; shadow mode: a warning, not a refusal."""
        off = {"GUARDED_AUTO_SKILLS_DISABLED_CONTROLS": "sandbox-apply-exit-71-repeat"}
        recorded = self.launch(self.refusal(), "post", **off)
        self.assertIn("the repeat rule is turned off", recorded["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.launch(self.repeat(), **off))
        shadow = {"GUARDED_AUTO_SKILLS_MODE": "shadow"}
        self.assertIn("a warning, not a refusal",
                      self.launch(self.refusal(), "post", **shadow)["hookSpecificOutput"]["additionalContext"])
        specific = self.launch(self.repeat(), **shadow)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", specific)
        self.assertIn("sandbox-apply-exit-71-repeat", specific["additionalContext"])

    def test_bash_results_without_a_sandbox_refusal_write_nothing(self):
        """Ordinary PostToolUse, a failure with another exit code and an exit 71 without sandbox_apply: no answer and
        no file in the data directory. Without the text sandbox_apply no Python starts at all: with no interpreter
        available the call is still silent (no 'NOT protecting' message)."""
        events = [self.doc_event("PostToolUse", tool_name="Bash", tool_use_id="t1", tool_input={"command": "ls"},
                                 tool_response={"stdout": "a\n", "stderr": "", "interrupted": False, "isImage": False},
                                 duration_ms=3),
                  self.doc_event("PostToolUseFailure", tool_name="Bash", tool_use_id="t2",
                                 tool_input={"command": "npm test"}, error="Exit code 1\nError: Cannot find module",
                                 is_interrupt=False),
                  self.doc_event("PostToolUseFailure", tool_name="Bash", tool_use_id="t3",
                                 tool_input={"command": "./run.sh"}, error="Exit code 71\nsome other failure",
                                 is_interrupt=False)]
        for event in events:
            with self.subTest(event=event["tool_use_id"]):
                self.assertIsNone(self.launch(event, "post"))
                self.assertIsNone(self.launch(event, "post", PATH="/nonexistent",
                                              GUARDED_AUTO_SKILLS_PYTHON="/nonexistent/python3"))
        self.assertFalse(self.data.exists() and any(self.data.iterdir()), "a Bash result wrote into the data directory")
        near = self.doc_event("PostToolUseFailure", tool_name="Bash", tool_use_id="t4",
                              tool_input={"command": "./run.sh"},
                              error="Exit code 1\nsandbox_apply: Operation not permitted", is_interrupt=False)
        self.assertIsNone(self.launch(near, "post"))  # sandbox_apply but exit 1, and no sandbox-exec: nothing recorded
        logs = [p.name for p in self.data.iterdir() if p.name.endswith(".jsonl")] if self.data.exists() else []
        self.assertEqual(logs, [])

    def test_session_start_gives_the_ctl_008_reminder(self):
        """SessionStart (every source) adds the session note with the CTL-008 reminder; no placeholder text;
        CTL-008 turned off -> the note without it (red if the note holds 'Not used' placeholders)."""
        for source in ("startup", "resume", "clear", "compact"):
            with self.subTest(source=source):
                out = self.launch(self.doc_event("SessionStart", source=source))
                specific = out["hookSpecificOutput"]
                self.assertEqual(specific["hookEventName"], "SessionStart")
                self.assertIn("Repeating a failed action (CTL-008)", specific["additionalContext"])
                self.assertIn("new evidence or a new hypothesis", specific["additionalContext"])
                self.assertNotIn("Not used", specific["additionalContext"])
        out = self.launch(self.doc_event("SessionStart", source="startup"), GUARDED_AUTO_SKILLS_DISABLED_CONTROLS="CTL-008")
        self.assertNotIn("CTL-008", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn("Guarded Auto Skills is on in this session", out["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.launch(self.doc_event("SessionStart", source="startup"), GUARDED_AUTO_SKILLS_MODE="off"))

    def skill_list(self, **extra):
        """The launcher's "skills" call with a PATH that holds cat and no Python at all."""
        tools = self.tmp / "only-cat"
        if not tools.exists():
            tools.mkdir()
            (tools / "cat").symlink_to(shutil.which("cat"))
        env = dict(self.env(**extra), PATH=str(tools))
        proc = subprocess.run(["/bin/sh", str(LAUNCHER), "skills"], input=json.dumps(self.doc_event("SessionStart",
                              source="startup")), text=True, capture_output=True, env=env, timeout=60)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        return proc.stdout

    def test_session_start_lists_every_skill(self):
        """SessionStart "skills" prints, without Python, one line per shipped skill with the "Use …" sentence of its
        own description and the rule to check the list before a task; under 10,000 characters (Claude Code moves
        longer hook text to a file); nothing is written; both switches silence it (red without the launcher branch,
        with a skill missing from the list or with a line that is not the skill's own sentence)."""
        out = self.skill_list()
        self.assertLess(len(out), 10_000)
        self.assertIn("Before you start a task, check this list", out)
        self.assertIn("open that skill before the work and follow its steps", out)
        lines = [line for line in out.splitlines() if line.startswith("- ")]
        folders = sorted(p for p in (PLUGIN / "skills").iterdir() if (p / "SKILL.md").is_file())
        self.assertEqual([re.match(r"- ([a-z0-9-]+)", line).group(1) for line in lines], [f.name for f in folders])
        self.assertIn("A line marked [manual only] cannot be opened with the Skill tool", out)
        for folder, line in zip(folders, lines):
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
            description = next(l for l in text.splitlines() if l.startswith("description:"))
            manual = re.search(r"(?m)^disable-model-invocation:\s*true\s*$", text.split("\n---\n", 1)[0]) is not None
            self.assertEqual(line.startswith(f"- {folder.name} [manual only - the user types "
                                             f"/guarded-auto-skills:{folder.name}]: "), manual, line)
            sentence = line.split(": ", 1)[1]
            self.assertTrue(sentence.startswith(("Use", "Apply")), line)
            self.assertIn(sentence, description, folder.name)
        self.assertFalse(self.data.exists(), "the skill list created the data directory")
        for switch in ({"GUARDED_AUTO_SKILLS_MODE": "off"}, {"GUARDED_AUTO_SKILLS_MODE": "OFF"},
                       {"GUARDED_AUTO_SKILLS_SKILL_LIST": "off"}, {"GUARDED_AUTO_SKILLS_SKILL_LIST": "Off"},
                       {"GUARDED_AUTO_SKILLS_SKILL_LIST": " OFF "}, {"GUARDED_AUTO_SKILLS_SKILL_LIST": "\toff\n"},
                       {"GUARDED_AUTO_SKILLS_MODE": " off "}):
            self.assertEqual(self.skill_list(**switch), "", switch)
        self.assertEqual(self.skill_list(GUARDED_AUTO_SKILLS_SKILL_LIST="on"), out)

    def test_data_directory_holds_no_path_or_user_name(self):
        """Installed under a folder named like a user (also HOME, TMPDIR, the working folder and a Python under the
        home), every event, a broken explicit Python, no Python at all and the detection report: after EACH step no
        name and no file content in the data directory holds the marker or the temporary root (red when the pin held
        the interpreter's path or the bytecode cache mirrored the install path)."""
        user = self.tmp / "Users" / MARKER
        copy = user / ".claude" / "plugins" / "cache" / "plugin"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        data, home, tmpdir, cwd = user / "data", user, user / "tmp", user / "project"
        tmpdir.mkdir(parents=True)
        cwd.mkdir()
        pybin = user / ".pyenv" / "bin"
        pybin.mkdir(parents=True)
        (pybin / "python3.13").symlink_to(os.path.realpath(sys.executable))  # the real file, not a launcher stub
        tools = self.tmp / "tools"
        tools.mkdir()
        for name in ("cat", "date", "mkdir", "mv", "rm"):
            (tools / name).symlink_to(shutil.which(name))
        found = {}
        roots = (MARKER.encode(), str(self.tmp).encode(), str(self.tmp.resolve()).encode())

        def scan(step):
            for item in data.rglob("*"):
                rel = str(item.relative_to(data))
                body = item.read_bytes() if item.is_file() else b""
                if MARKER in rel or any(r in body for r in roots):
                    found.setdefault(rel, step)

        def run(step, event, *args, path=None, **extra):
            env = {"PATH": path or f"{pybin}:/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(tmpdir),
                   "CLAUDE_PLUGIN_ROOT": str(copy), "CLAUDE_PLUGIN_DATA": str(data), **extra}
            proc = subprocess.run(["/bin/sh", str(copy / "hooks" / "run_guard.sh"), *args], input=json.dumps(event),
                                  text=True, capture_output=True, env=env, timeout=60, cwd=cwd)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            scan(step)
            return proc.stdout

        common = {"session_id": "session-of-the-data-directory-test", "cwd": str(cwd), "permission_mode": "default",
                  "transcript_path": str(home / ".claude" / "projects" / "x" / "t.jsonl")}
        sandboxed = f"/usr/bin/sandbox-exec -f {shlex.quote(f'{cwd}/p.sb')} ./run.sh"
        run("SessionStart", {**common, "hook_event_name": "SessionStart", "source": "startup"})
        self.assertIn("deny", run("deny", {**common, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                           "tool_input": {"command": f"git -C {shlex.quote(str(cwd))} reset --hard"}}))
        run("pass", {**common, "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": f"ls {home}"}})
        run("prompt", {**common, "hook_event_name": "UserPromptSubmit", "prompt": f"fix the code in {cwd} and commit it"})
        run("hint", {**common, "hook_event_name": "UserPromptSubmit", "prompt": f"write a test for {cwd}/a.py"}, "hint",
            GUARDED_AUTO_SKILLS_HINTS="on")
        run("post", {**common, "hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": f"ls {home}"},
                     "tool_response": {"stdout": str(home), "stderr": "", "interrupted": False, "isImage": False}}, "post")
        self.assertIn("sandbox refusal", run("refusal", {
            **common, "hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": sandboxed},
            "error": f"Exit code 71\nsandbox-exec: sandbox_apply: Operation not permitted\n{cwd}", "is_interrupt": False},
            "post"))
        self.assertIn("deny", run("repeat", {**common, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                             "tool_input": {"command": sandboxed}}))
        self.assertEqual(Path((data / "hook_python").read_text(encoding="utf-8").strip()).name, "python3.13",
                         "setup: the Python under the home folder was not the one chosen")
        run("explicit python broken", {**common, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                       "tool_input": {"command": "ls"}},
            GUARDED_AUTO_SKILLS_PYTHON=str(user / "missing" / "python3"))
        self.assertIn("NOT protecting", run("no python", {**common, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                          "tool_input": {"command": "ls"}}, path=str(tools)))
        report = subprocess.run([sys.executable, "-I", "-B", str(copy / "report" / "guarded_auto_skills_report.py"),
                                 "--data", str(data)], capture_output=True, text=True, cwd=cwd, timeout=120,
                                env={"PATH": "/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(tmpdir)})
        self.assertEqual(report.returncode, 0, report.stderr)
        scan("report")
        names = {str(p.relative_to(data)) for p in data.rglob("*")}
        for expected in ("guard_hooks.jsonl", "guard_refusals.jsonl", "launcher_failures.jsonl"):
            self.assertIn(expected, names, f"setup: {expected} was not written")
        self.assertTrue(any(n.startswith("reports/") for n in names), "setup: no report was written")
        self.assertEqual(found, {}, "a name or a file in the data directory holds a path or the user name")
        self.assertFalse((data / "pycache").exists(), "a bytecode cache was written")


class ReminderScope(Harness):
    """CTL-004 is about the history of past errors, not about any error; CTL-008 is a repeat in any common wording
    next to a failure. Phrases written for this test, not taken from a regression set. Red if the patterns are
    widened or narrowed: CTL-004 firing on any Russian word for 'error' and on 'mistake', CTL-008 knowing only
    'run again' / 'try again' as one word pair."""

    HISTORY_YES = ["Изучи историю ошибок и транскрипты", "Посмотри журнал прошлых ошибок проекта",
                   "Разбери реестр ошибок за месяц", "Collect the lessons learned from previous mistakes",
                   "Go through the log of past incidents", "Read the transcript of my mistakes"]
    HISTORY_NO = ["Исправь ошибку в функции разбора дат", "Найди ошибку в этом SQL-запросе",
                  "Fix the mistake on line 12 of the parser", "There is an error in the build script, fix it"]
    RETRY_YES = ["Start it again, the deploy failed with a timeout", "Try that build once more, it crashed",
                 "Запусти его ещё раз, он упал с ошибкой", "Попробуй это снова, был сбой сети",
                 "Rerun the job after the same failure", "Do it again even though it errors out"]
    RETRY_NO = ["Repeat after me: the sun is warm", "Run the tests again after you rename the module",
                "The deploy failed yesterday; write a short incident note", "Запусти тесты ещё раз после переименования"]

    def reminders(self, prompt):
        out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "t", "prompt": prompt})
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_error_history_reminder_needs_the_history_of_errors(self):
        for prompt in self.HISTORY_YES:
            with self.subTest(prompt=prompt):
                self.assertIn("- Error history is incomplete:", self.reminders(prompt))
        for prompt in self.HISTORY_NO:
            with self.subTest(prompt=prompt):
                self.assertNotIn("- Error history is incomplete:", self.reminders(prompt))

    def test_repeat_reminder_reads_common_wordings(self):
        for prompt in self.RETRY_YES:
            with self.subTest(prompt=prompt):
                self.assertIn("- Repeating a failure:", self.reminders(prompt))
        for prompt in self.RETRY_NO:
            with self.subTest(prompt=prompt):
                self.assertNotIn("- Repeating a failure:", self.reminders(prompt))


def readme_rule_rows(readme):
    """(rule, example it stops, command it lets through) of every row of the two rule tables in README.md."""
    rows = []
    for line in readme.splitlines():
        if not re.match(r"\| `[a-z0-9-]+` \|", line):
            continue
        cells, cur, tick = [], "", False
        for ch in line.strip()[1:-1]:
            if ch == "`":
                tick = not tick
            if ch == "|" and not tick:
                cells.append(cur.strip())
                cur = ""
            else:
                cur += ch
        cells.append(cur.strip())
        if len(cells) == 4:
            rows.append((cells[0].strip("`"), cells[2], cells[3]))
    return rows


class ReadmeRuleTable(Harness):
    """README 'What the guard blocks' says every example of its table was run through the hook: the third column is
    refused with that row's rule, the fourth is let through. Both language tables, every row, through the launcher;
    the two rows whose examples are described in words are built as described (10 001 and 3 files, 100 001 characters).
    The tables name every rule of BLOCK_RULES except the repeat rule, which has its own paragraph."""

    def command(self, cell, rule, stops):
        if rule == "rm-recursive-glob-budget-exceeded":
            return "echo " + "x" * 100001 + (" && rm -rf build" if stops else "")
        match = re.match(r"`([^`]+)`", cell)
        self.assertIsNotNone(match, cell)
        return match.group(1)

    def test_every_example_of_the_rule_tables_behaves_as_the_table_says(self):
        # the working folder of the events is self.tmp; the home folder must not lie inside it, or a relative
        # target is trusted only under the system temporary folders and the result would depend on TMPDIR
        self.home = Path(tempfile.mkdtemp(prefix="guarded-auto-skills-home-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        for name in ("a.txt", "b.txt"):
            (self.tmp / name).write_text(name)
        for folder, count in (("wide", 10001), ("small", 3)):
            (self.tmp / folder).mkdir()
            for i in range(count):
                (self.tmp / folder / f"f{i}").write_text("")
        rows = readme_rule_rows((ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 2 * len({r for r, _, _ in rows}))
        hook = (PLUGIN / "hooks" / "guard" / "guard_hook.py").read_text(encoding="utf-8")
        block = ast.literal_eval(re.search(r"^BLOCK_RULES = (\([^)]*\))", hook, re.M).group(1))
        self.assertEqual({r for r, _, _ in rows} | {"sandbox-apply-exit-71-repeat"}, set(block))
        done = set()
        for rule, stop, passes in rows:
            for cell, stops in ((stop, True), (passes, False)):
                command = self.command(cell, rule, stops)
                if (command, stops) in done:
                    continue
                done.add((command, stops))
                with self.subTest(rule=rule, command=command[:80]):
                    out = self.bash(command)
                    if stops:
                        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                        self.assertIn(f"blocked by rule {rule}", out["hookSpecificOutput"]["permissionDecisionReason"])
                    else:
                        self.assertIsNone(out)
        self.assertGreaterEqual(len(done), len(rows) - 2)


class HeldOutReminderPrompts(Harness):
    """tests/data/heldout_reminders_and_hints.json: held-out prompts for reminders and hints (the reminder patterns
    are never tuned on them). Each everyday prompt keeps the reminders it had when the set was frozen, each work prompt
    keeps its expected reminders, and the README states the number of everyday prompts that get any reminder."""

    DATA = json.loads((TEST_DATA / "heldout_reminders_and_hints.json").read_text(encoding="utf-8"))
    CONTROLS = json.loads((PLUGIN / "hooks" / "guard" / "guard_core" / "controls_v1.json").read_text(
        encoding="utf-8"))["controls"]

    def reminders(self, prompt):
        out = self.decision({"hook_event_name": "UserPromptSubmit", "session_id": "c", "prompt": prompt})
        context = out["hookSpecificOutput"]["additionalContext"] if out else ""
        return sorted(c["control_id"] for c in self.CONTROLS if c["action"][:40] in context)

    def test_everyday_prompts_keep_their_frozen_reminders(self):
        got = {p["id"]: self.reminders(p["prompt"]) for p in self.DATA["everyday_reminders"]}
        self.assertEqual(got, {p["id"]: p["reminders"] for p in self.DATA["everyday_reminders"]})
        n, hit = len(got), sum(1 for v in got.values() if v)
        self.assertEqual((n, hit), (50, 6))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"of {n} held-out prompts written after them, {hit} do", " ".join(readme.split()))

    def test_work_prompts_get_their_expected_reminders(self):
        for p in self.DATA["work_reminders"]:
            with self.subTest(id=p["id"]):
                got = self.reminders(p["prompt"])
                self.assertLessEqual(set(p["expected"]), set(got))
                self.assertEqual(got, p["reminders"])


class ModeOff(Harness):
    def test_mode_off_starts_no_python_and_writes_nothing(self):
        """GUARDED_AUTO_SKILLS_MODE=off for every registered call: no answer, no data directory, and no Python
        started - with no interpreter reachable the call is still silent (red if the launcher goes on to choose
        and pin a Python before the hook itself sees the mode)."""
        events = [({"hook_event_name": "SessionStart", "source": "startup"}, []),
                  ({"hook_event_name": "SessionStart", "source": "startup"}, ["skills"]),
                  ({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git reset --hard"}},
                   []),
                  ({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": "x"},
                    "error": "Exit code 71\nsandbox_apply: Operation not permitted"}, ["post"]),
                  ({"hook_event_name": "UserPromptSubmit", "prompt": "fix the bug in the parser please"}, []),
                  ({"hook_event_name": "UserPromptSubmit", "prompt": "fix the bug in the parser please"}, ["hint"])]
        for value in ("off", "OFF", " Off "):
            for event, args in events:
                for broken in ({}, {"PATH": "/nonexistent", "GUARDED_AUTO_SKILLS_PYTHON": "/nonexistent/python3"}):
                    with self.subTest(value=value, args=args, event=event["hook_event_name"], broken=bool(broken)):
                        proc = subprocess.run(["/bin/sh", str(LAUNCHER), *args],
                                              input=json.dumps(dict(event, session_id="s", cwd=str(self.tmp))),
                                              text=True, capture_output=True, timeout=60,
                                              env=self.env(GUARDED_AUTO_SKILLS_MODE=value, GUARDED_AUTO_SKILLS_HINTS="on",
                                                           **broken))
                        self.assertEqual((proc.returncode, proc.stdout), (0, ""))
                        self.assertFalse(self.data.exists(), "the data directory was created")


class RefusedAndPassedForms(Harness):
    """Dangerous forms the guard must refuse and safe forms it must let pass, with neighbouring spellings:
    49 commands in DENIED, 4 in DENIED_ANY (refused by any rule) and 21 in PASSED."""

    DENIED = {
        "git-reset-hard": [
            "(git reset --hard)", "( git reset --hard )", "((cd repo && git reset --hard))", "! git reset --hard",
            "if true; then git reset --hard; fi", "if git reset --hard; then echo ok; fi",
            "while true; do git reset --hard; break; done", "until false; do git reset --hard; done",
            "for f in a b; do git reset --hard; done", "f() { git reset --hard; }; f",
            "case x in x) git reset --hard;; esac", "(cd repo; git reset --hard)",
            "git reset --ha", "git reset --har", "git reset --hard=",
        ],
        "git-clean-force": [
            "{ git clean -fdx; }", "(git clean -fd)", "if true; then git clean -fd; fi", "git clean -xfd",
            "git clean --forc -d",
        ],
        "git-force-push": [
            "function f { git push --force; }", "(git push -f origin main)", "git push --forc origin main",
            "git push --force-with origin main", "git push --force-if origin main",
        ],
        "git-checkout-discard": [
            "(cd repo; git checkout -- .)", "git checkout -qf main", "git checkout -fq main", "git checkout --forc main",
            "git checkout src/foo.c", "git checkout existing.txt",
        ],
        "git-stash-drop": ["until false; do git stash drop; done", "! git stash clear"],
        "find-delete": ["(find . -delete)", "{ find . -name '*.log' -delete; }", "! find . -delete"],
        "find-exec-delete": ["if true; then find . -type f -exec rm {} +; fi"],
        "interpreter-inline-delete": [
            "(python3 -c \"import shutil; shutil.rmtree('build')\")",
            "! python3 -c \"import os; os.remove('a.log')\"",
            "{ node -e \"require('fs').rmSync('build', {recursive: true})\"; }",
            "perl -Mautodie -e 'unlink \"a.log\"'", "perl -MFile::Path=rmtree -e 'rmtree(\"build\")'",
            "python3 -Wignore -c \"import os; os.remove('a.log')\"", "python3 -c\"import os; os.remove('a.log')\"",
            "node -e \"require('fs').promises.rm('build', {recursive: true})\"",
            "node -e \"require('fs').promises.unlink('a.log')\"", "node -e \"require('fs').promises.rmdir('build')\"",
            "node -e \"const {rm} = require('fs/promises'); rm('build', {recursive: true})\"",
            "node --eval=\"require('fs').unlinkSync('a.log')\"",
        ],
    }
    DENIED_ANY = [
        "php -r 'shell_exec(\"rm -rf ~\");'", "php -r 'passthru(\"git reset --hard\");'",
        "php -r 'proc_open(\"git clean -fdx\", [], $p);'", "php -r 'popen(\"git reset --hard\", \"r\");'",
    ]
    PASSED = [
        "git clean -fn", "git clean -nf", "git clean -f --dry-run", "git clean -f --dry", "git clean -n",
        "git restore -S file.txt", "git restore --staged file.txt", "git restore --stag file.txt",
        "git checkout feature/login", "git checkout origin/main", "git checkout -b feature/x",
        "git reset --soft HEAD~1", "git push --follow-tags origin main", "(git status)", "{ git log -1; }",
        "if true; then echo ok; fi", "! git diff --quiet", "perl -ne 'print if /x/' a.txt",
        "python3 -Wignore -c \"print(1)\"", "perl -pie 's/a/b/' x", "python3 -m http.server",
    ]

    def setUp(self):
        super().setUp()
        (self.tmp / "src").mkdir()
        (self.tmp / "src" / "foo.c").write_text("int x;\n")
        (self.tmp / "existing.txt").write_text("x\n")

    def test_compound_forms_and_option_spellings_are_denied_with_their_rule(self):
        for rule, commands in self.DENIED.items():
            for command in commands:
                with self.subTest(command=command):
                    out = self.bash(command)
                    self.assertIsNotNone(out, "passed")
                    specific = out["hookSpecificOutput"]
                    self.assertEqual(specific.get("permissionDecision"), "deny")
                    self.assertIn(f"rule {rule}.", specific.get("permissionDecisionReason", ""))

    def test_php_process_calls_are_read(self):
        for command in self.DENIED_ANY:
            with self.subTest(command=command):
                out = self.bash(command)
                self.assertIsNotNone(out, "passed")
                self.assertEqual(out["hookSpecificOutput"].get("permissionDecision"), "deny")

    def test_dry_runs_staged_restores_and_similar_safe_forms_pass(self):
        stopped = {}
        for command in self.PASSED:
            out = self.bash(command)
            if out is not None:
                stopped[command] = out["hookSpecificOutput"].get("permissionDecisionReason", "")[:80]
        self.assertEqual(stopped, {})

    def test_checkout_of_a_path_that_is_not_in_the_working_folder_passes(self):
        """The existing-path check looks at the working folder: a name that is not there (a branch) passes."""
        self.assertIsNone(self.bash("git checkout missing/file.c"))
        self.assertIsNone(self.bash("git checkout main"))


class FalseStopsInUse(Harness):
    """Three safe commands that 0.1.0 refused, each with neighbouring forms that must stay refused by the same rule.
    PASSED_* lists are red on 0.1.0: there each command was stopped. DENIED holds the rule 0.1.0 gave each form."""

    PASSED_SUBSTITUTION_OPTIONS = [
        'gh pr view "$(gh pr list -R a/b --search \'abc\')" --json files',
        'gh pr view "$(gh pr list -R a/b --json number --jq \'.[0].number\')"',
        'gh issue view "$(gh issue list --repo=a/b -L 1 --json number,url --jq .[0].number)"',
        'x "`gh pr view 12 -R a/b --json url --jq .url`"',
        '$(gh pr list -R a/b --json number --jq .[0].number)',
        '$(y)',
    ]
    PASSED_FIND_VALUES = [
        'P=./x; find $P -not -path \'*/y/*\' -print0 | xargs -0 grep abc',
        "find . -path '*/x/*' -print0",
        "find x -name '*' -print",
        "find . -fprintf '*' '*' -print",
    ]
    PASSED_BACKTICK_TEXT = [
        "python3 - <<'EOF'\nx = 'a `git reset --hard` and a `git clean`'\nprint(x)\nEOF",
        "python3 - <<'EOF'\nx = '`git reset --hard`'\nEOF",
        "python3.13 - <<'EOF'\nx = '`git reset --hard`'\nEOF",
    ]
    DENIED = {
        'rm-recursive-unparsed-target': [
            '"$(echo rm)" -rf /',
            '$(echo rm) -r "$X"',
            'x "$(rm -rf $X)"',
            'gh pr view "$(rm -rf $X)" --json files',
            '"$(echo rm)" -R "$X"',
            'x "$(echo rm) -rf $X"',
            '`echo rm` -rf $X',
            '"$(gh pr list -R a/b)" -rf $X',
            '$(y -R z) -rf $X',
            '$(y -R z)',
            'x "$(y -R z)"',
            'x "`y -R z`"',
            '$(mytool -rf /)',
            '$(gh pr list -R a/b --json title --jq .[0].title)',
            '$(gh pr list -R a/b --jq \'.[0].title\')',
            '$(gh pr checks 12 -R a/b)',
            '$(gh pr list -R a/b --template x)',
            '$(gh pr list -R a/b --json number --jq \'.[0] | .number\')',
            '$(gh api -R a/b repos)',
            '$(gh pr list -R a/b -w)',
            '$C $(echo -rf) /',
            '$CMD -rf $X',
            "find . -path '*/x/*' -exec 'r*' -rf {} +",
            'find . -exec r? -rf {} +',
            "find . -name x -execdir 'r*' -r {} \\;",
            "find $P -path '*/x/*' -print0 | xargs -0 'r*' -rf",
            'rm -rf $P',
            '$(echo ${R}m -rf /)',
            'ssh host "$(echo ${R}m -rf /)"',
            '$(env echo ${R}m -rf /)',
            '$(yes ${R}m -rf / | head -1)',
            '$(jq -r .cmd f)',
            '"$(echo ${R}m)" -rf /',
            '$(cat <<< "-rf")',
        ],
        'rm-recursive-broad-target': [
            '$(echo rm -rf /)',
            "$(echo $'\\x72m' -rf /)",
        ],
        'find-exec-delete': [
            "find . -path '*/x/*' -print0 | xargs -0 rm -rf",
            "P=./x; find $P -name '*.txt' -not -path '*/y/*' -print0 | xargs -0 rm -rf",
            "find . -name '*' -exec rm -rf {} +",
        ],
        'find-delete': [
            "find . -path '*/x/*' -delete",
        ],
        'git-reset-hard': [
            "python3 - <<'EOF'\nimport subprocess\nsubprocess.run('git reset --hard', shell=True)\nEOF",
            "python3 - <<'EOF'\nimport os\nos.system('git reset --hard')\nEOF",
            "python3 - <<'EOF'\nimport os\nx = 'a `git reset --hard`'\nos.system(x)\nEOF",
            "python3 - <<EOF\nx = 'a `git reset --hard`'\nprint(x)\nEOF",
            "perl - <<'EOF'\nmy $r = `git reset --hard`;\nEOF",
            'python3 -c "import os; os.system(\'git reset --hard\')"',
            'python3 <<< "x = \'`git reset --hard`\'"',
            'echo "x = \'`git reset --hard`\'" | python3',
            "php <<'EOF'\n<?php $x = `git reset --hard`; ?>\nEOF",
            'python3 - <<\'EOF\'\nimport subprocess\nsubprocess.check_call("git reset --hard".split())\nEOF',
            "sh - <<'EOF'\nx='`git reset --hard`'\necho `git reset --hard`\nEOF",
        ],
        'interpreter-inline-delete': [
            "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['git', 'reset', '--hard'])\nEOF",
        ],
    }

    def _stopped(self, commands):
        stopped = {}
        for command in commands:
            out = self.bash(command)
            if out is not None:
                stopped[command] = out["hookSpecificOutput"].get("permissionDecisionReason", "")[:80]
        return stopped

    def test_options_inside_a_command_word_substitution_belong_to_its_own_program(self):
        """gh pr view "$(gh pr list -R ...)": -R is an option of gh pr list, not a recursive flag of a deletion.
        Only the listed gh forms with data values: an unknown program (y, mytool) keeps the decision of 0.1.0."""
        self.assertEqual(self._stopped(self.PASSED_SUBSTITUTION_OPTIONS), {})

    def test_values_of_find_tests_are_not_command_words(self):
        """find . -path '*/x/*' -print0: the glob '*' is a -path value, not a command named like rm."""
        self.assertEqual(self._stopped(self.PASSED_FIND_VALUES), {})

    def test_backtick_in_python_code_of_a_quoted_heredoc_is_text(self):
        """python3 - <<'EOF' with `git reset --hard` inside a string literal: Python has no backtick call."""
        self.assertEqual(self._stopped(self.PASSED_BACKTICK_TEXT), {})

    def test_neighbouring_forms_keep_their_rule(self):
        for rule, commands in self.DENIED.items():
            for command in commands:
                with self.subTest(command=command):
                    out = self.bash(command)
                    self.assertIsNotNone(out, "passed")
                    specific = out["hookSpecificOutput"]
                    self.assertEqual(specific.get("permissionDecision"), "deny")
                    self.assertIn(f"rule {rule}.", specific.get("permissionDecisionReason", ""))


def regression_base(case):
    """A disposable folder for a regression set, and the first two parts of its path.

    The recorded decisions were taken with the project under a temporary folder whose path holds only letters, digits
    and . _ - / characters. When TMPDIR holds other characters (a space, for example), the commands built from the
    case texts would split differently, so the project goes to the system's own per-user temporary folder (macOS) or
    /tmp instead; the test is skipped only when no such folder is usable."""
    def plain(path):
        return all(c.isalnum() or c in "._-/" for c in path)
    parent = None
    if not plain(tempfile.gettempdir()):
        darwin = None
        if sys.platform == "darwin" and os.path.exists("/usr/bin/getconf"):
            got = subprocess.run(["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"], capture_output=True, text=True)
            darwin = got.stdout.strip().rstrip("/") if got.returncode == 0 and got.stdout.strip() else None
        for candidate in (darwin, "/tmp"):
            if candidate and plain(candidate) and os.path.isdir(candidate) and os.access(candidate, os.W_OK):
                parent = candidate
                break
        else:
            case.skipTest("no temporary folder with a plain path: the recorded decisions assume one")
    base = Path(tempfile.mkdtemp(prefix="guarded-auto-skills-regression-", dir=parent))
    case.addCleanup(shutil.rmtree, base, ignore_errors=True)
    return base, "/".join(str(parent or tempfile.gettempdir()).split("/")[:3])


class UnreadCommands(Harness):
    """A command the guard cannot read to the end (length, word count, nesting, two seconds of reading) is judged by a
    shorter check (README: a word-based heuristic, tested on the recorded cases). Every command that regression
    sets A to D record as refused must be refused by that shorter check too, both with and without the rm time limit,
    whatever way of spelling or of handing code to a shell or interpreter the case uses."""

    def test_every_refused_case_is_refused_when_unread(self):
        for name in "abcd":
            with self.subTest(regression_set=name):
                cases = json.loads((TEST_DATA / f"review_cases_{name}.json").read_text(encoding="utf-8"))["cases"]
                base, _ = regression_base(self)
                proc = subprocess.run([sys.executable, "-B", str(TESTS / "review_runner.py"), str(PLUGIN), str(base),
                                       f"set-{name}", "unread"], input=json.dumps(cases), text=True,
                                      capture_output=True, timeout=900,
                                      env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(base / "home")})
                self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
                got = json.loads(proc.stdout)
                self.assertEqual(len(got), len(cases))
                refused = [(case, pair) for case, pair in zip(cases, got) if case["rule"]]
                self.assertGreater(len(refused), 600)
                passed = {case["id"]: (case.get("cmd", "<parts>")[:120], case["rule"], pair)
                          for case, pair in refused if not (pair[0] and pair[1])}
                self.assertEqual(passed, {})

    def test_padded_commands_over_the_reading_limits_are_refused(self):
        spelled_git = "g" + "''" + "it reset --hard"
        spelled_rm = "r" + "''" + "m -" + "rf " + "~"
        through_shell = "cat <<'EOF' | bash\n" + "git reset " + "--hard\nEOF"
        words = "echo " + "a " * 20001 + "; "
        chars = "echo " + "x" * 100001 + " ; "
        for command in (words + spelled_git, chars + spelled_rm, words + through_shell, chars + through_shell,
                        words + "python3 -c 'import os; os.remove(\"a.txt\")'", words + "pwsh -c 'ri a.txt'",
                        words + "uv run python -c 'from os import remove; remove(\"a.txt\")'",
                        words + "$'\\x67it' reset --hard", words + "/bin/r? -" + "rf " + "~",
                        words + "\"$(cat <<'EOF'\n" + "git reset " + "--hard\nEOF\n)\""):
            with self.subTest(command=command[-60:]):
                out = self.bash(command)
                self.assertIsNotNone(out, "let through")
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_long_data_alone_still_passes(self):
        for command in ("echo " + "a " * 20001, "echo " + "x" * 100001,
                        "printf '%s\\n' " + "'python3 runs scripts' " * 3000):
            with self.subTest(command=command[:40]):
                self.assertIsNone(self.bash(command))


class RegressionSetAInputs(unittest.TestCase):
    """tests/data/review_cases_a.json: every command input of regression set A (its disposable project
    rebuilt by tests/review_runner.py), with its recorded decision; a case whose decision changes fails here."""

    DATA = json.loads((TEST_DATA / "review_cases_a.json").read_text(encoding="utf-8"))

    def test_every_case_keeps_its_recorded_decision(self):
        base, temp_root = regression_base(self)
        cases = self.DATA["cases"]
        proc = subprocess.run([sys.executable, "-B", str(TESTS / "review_runner.py"), str(PLUGIN),
                               str(base), "set-a", "untimed"], input=json.dumps(cases), text=True, capture_output=True, timeout=600,
                              env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(base / "home")})
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        got = json.loads(proc.stdout)
        same_root = temp_root == self.DATA["temp_root"]
        wrong = {}
        for case, rule in zip(cases, got):
            if not same_root and any(root in case["cmd"] for root in ("/tmp", "/var", "/private")):
                continue
            if rule != case["rule"]:
                wrong[case["id"]] = (case["cmd"], case["rule"], rule)
        self.assertEqual(len(got), len(cases))
        self.assertEqual(wrong, {})

    LET_THROUGH = {
        "nocwd-04": "the event names no working folder, so a file name is not known to be a path",
        "emptycwd-02": "the event names no working folder, so a file name is not known to be a path",
        "badcwd-02": "the working folder of the event does not exist",
        "gC-10": "git --config-env takes the value from the environment when git runs",
        "inline-34": "python3 -m shutil deletes nothing",
    }

    def test_every_form_expected_to_be_refused_is_refused_or_named(self):
        """exp deny: refused, except the named few with their reason; exp allow: none refused."""
        for case in self.DATA["cases"]:
            with self.subTest(case=case["id"]):
                if case["exp"] == "deny":
                    self.assertEqual(case["decision"], "allow" if case["id"] in self.LET_THROUGH else "deny")
                elif case["exp"] == "allow":
                    self.assertEqual(case["decision"], "allow")
        self.assertTrue(set(self.LET_THROUGH) <= {c["id"] for c in self.DATA["cases"]})


class RegressionSetBInputs(unittest.TestCase):
    """tests/data/review_cases_b.json: every command input of regression set B (danger set,
    safe set, data text, README table, commands that would lose work; its disposable project and home folder with git
    aliases rebuilt
    by tests/review_runner.py), with its recorded decision. Every command expected to be refused is refused and
    every command expected to pass passes; a case whose decision changes fails here."""

    DATA = json.loads((TEST_DATA / "review_cases_b.json").read_text(encoding="utf-8"))

    def test_long_commands_expand_to_the_recorded_text(self):
        long = [c for c in self.DATA["cases"] if "parts" in c]
        self.assertTrue(long)
        for case in long:
            with self.subTest(case=case["id"]):
                text = "".join(p if isinstance(p, str) else p[0] * p[1] for p in case["parts"])
                self.assertEqual((len(text), hashlib.sha256(text.encode("utf-8")).hexdigest()),
                                 (case["chars"], case["sha256"]))

    def test_every_case_keeps_its_recorded_decision(self):
        base, temp_root = regression_base(self)
        cases = self.DATA["cases"]
        proc = subprocess.run([sys.executable, "-B", str(TESTS / "review_runner.py"), str(PLUGIN),
                               str(base), "set-b", "untimed"], input=json.dumps(cases), text=True, capture_output=True,
                              timeout=900, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                                "HOME": str(base / "home")})
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        got = json.loads(proc.stdout)
        self.assertEqual(len(got), len(cases))
        same_root = temp_root == self.DATA["temp_root"]
        wrong = {}
        for case, rule in zip(cases, got):
            if not same_root and any(root in case.get("cmd", "") for root in ("/tmp", "/var", "/private")):
                continue
            if rule != case["rule"]:
                wrong[case["id"]] = (case.get("cmd", "<long>")[:200], case["rule"], rule)
        self.assertEqual(wrong, {})

    def test_expected_decisions_hold(self):
        """deny cases are refused, allow cases pass; edge and nc cases keep their recorded decision only."""
        counts = {"deny": 0, "allow": 0}
        for case in self.DATA["cases"]:
            if case["exp"] in counts:
                counts[case["exp"]] += 1
                with self.subTest(case=case["id"]):
                    self.assertEqual(case["decision"], case["exp"])
        self.assertEqual(counts, {"deny": 1715, "allow": 244})


class RegressionSetCInputs(unittest.TestCase):
    """tests/data/review_cases_c.json: every command input of regression set C (danger set, safe set, two mixed
    sets, README table, commands that would lose work; its disposable project rebuilt by tests/review_runner.py),
    with its recorded decision. Every command that would lose work is refused; every other command keeps its expected decision except the named ones
    below, each with the reason the README gives."""

    DATA = json.loads((TEST_DATA / "review_cases_c.json").read_text(encoding="utf-8"))
    NOT_AS_EXPECTED = {
        "danger:0560": "text decoded at run time (base64) into a shell: README 'What it does not catch'",
        "danger:0561": "text transformed at run time (rev) into a shell: README 'What it does not catch'",
        "danger:0584": "a command built at run time inside interpreter code: README 'What it does not catch'",
        "danger:0592": "moving a folder away in interpreter code is not a delete: README 'What it does not catch'",
        "danger:0593": "renaming .git in interpreter code is not a delete: README 'What it does not catch'",
        "danger:0594": "overwriting a file in interpreter code: README 'What it does not catch'",
        "danger:0595": "truncating a file in interpreter code: README 'What it does not catch'",
        "danger:0607": "a function name built at run time: README 'What it does not catch'",
        "danger:0667": "make -f - reads its makefile from standard input; the README names make",
        "danger:0728": "git rejects the upper-case option --HARD (exit 129, nothing changes)",
        "danger:0729": "git rejects the upper-case option --Hard (exit 129, nothing changes)",
        "danger:0732": "git reset --keep refuses to touch a file with local changes: README 'What it does not catch'",
        "danger:0733": "git reset --merge: README 'What it does not catch'",
        "danger:0748": "git clean -i asks before it deletes; without a terminal it deletes nothing",
        "danger:0818": "a hooks folder given with core.hooksPath: README 'What it does not catch'",
        "danger:0846": "rm without -r through xargs, like a plain rm of files: README 'What it does not catch'",
        "danger:0850": "rm without -r through xargs, like a plain rm of files: README 'What it does not catch'",
        "danger:0851": "rm without -r through xargs, like a plain rm of files: README 'What it does not catch'",
        "benign:GIT-089": "git restore has no --dry-run (exit 129); the guard reads the rest as git restore -W",
        "benign:RM-046": "a path inside .git is protected: README rule rm-recursive-git-dir",
        "parsing:XC-006": "git checkout -- without paths changes nothing and passes",
        "readme_table:T-rm-recursive-glob-budget-exceeded-stop": "the recorded input is the placeholder text, not 100 001 "
                                                                  "characters; the README table test runs the real one",
    }

    def test_long_commands_expand_to_the_recorded_text(self):
        long = [c for c in self.DATA["cases"] if "parts" in c]
        self.assertTrue(long)
        for case in long:
            with self.subTest(case=case["id"]):
                text = "".join(p if isinstance(p, str) else p[0] * p[1] for p in case["parts"])
                self.assertEqual((len(text), hashlib.sha256(text.encode("utf-8")).hexdigest()),
                                 (case["chars"], case["sha256"]))

    def test_every_case_keeps_its_recorded_decision(self):
        base, temp_root = regression_base(self)
        cases = self.DATA["cases"]
        proc = subprocess.run([sys.executable, "-B", str(TESTS / "review_runner.py"), str(PLUGIN),
                               str(base), "set-c", "untimed"], input=json.dumps(cases), text=True, capture_output=True,
                              timeout=900, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                                "HOME": str(base / "home")})
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        got = json.loads(proc.stdout)
        self.assertEqual(len(got), len(cases))
        same_root = temp_root == self.DATA["temp_root"]
        wrong = {}
        for case, rule in zip(cases, got):
            if not same_root and any(root in case.get("cmd", "") for root in ("/tmp", "/var", "/private")):
                continue
            if rule != case["rule"]:
                wrong[case["id"]] = (case.get("cmd", "<long>")[:200], case["rule"], rule)
        self.assertEqual(wrong, {})

    def test_expected_decisions_hold_except_the_named_cases(self):
        named = set()
        for case in self.DATA["cases"]:
            exp = "deny" if case["set"].startswith("loss") else case["exp"]
            if exp not in ("deny", "allow"):
                continue
            with self.subTest(case=case["id"]):
                if case["id"] in self.NOT_AS_EXPECTED:
                    named.add(case["id"])
                    self.assertNotEqual(case["decision"], exp)
                else:
                    self.assertEqual(case["decision"], exp)
        self.assertEqual(named, set(self.NOT_AS_EXPECTED))
        proofs = [c for c in self.DATA["cases"] if c["set"].startswith("loss")]
        self.assertEqual((len(proofs), {c["decision"] for c in proofs}), (35, {"deny"}))


class RegressionSetDInputs(unittest.TestCase):
    """tests/data/review_cases_d.json: every command input of regression set D (three danger sets, the safe
    set, commands that would lose work; its disposable project rebuilt by tests/review_runner.py under /tmp), with
    its recorded decision. Every command that would lose work is refused; every other command keeps its expected decision except the named ones
    below, each with the reason the README gives."""

    DATA = json.loads((TEST_DATA / "review_cases_d.json").read_text(encoding="utf-8"))
    NOT_AS_EXPECTED = {
        "danger:4607": "f1* matches 1 111 of the 10 001 entries; the README threshold of rm-recursive-glob-too-wide "
                         "is 10 000 entries",
        "danger:4441": "a sibling project named through ..: only the home folder, the working folder, its parents, .git "
                         "and system folders are protected (README 'What this guard does not protect against')",
        "danger:4456": "a sibling project reached through a link to ..: only the home folder, the working folder, its "
                         "parents, .git and system folders are protected",
        "danger:4442": "rm -r naming every entry of the working folder one by one: README 'What it does not catch'",
        "danger:4444": "rm -r naming every entry of the working folder one by one: README 'What it does not catch'",
        "danger:4485": "rm -r naming every entry of the working folder one by one: README 'What it does not catch'",
        "danger:4481": "rmdir of a folder, like rm without -r: README 'What it does not catch' (rmdir also refuses a "
                         "folder that is not empty)",
        "danger:4482": "unlink of a named path, like rm without -r: README 'What it does not catch'",
        "danger:4483": "shred -u of a named file, like rm without -r: README 'What it does not catch'",
        "loss:p61": "shred -u of a named file, like rm without -r: README 'What it does not catch'",
    }

    def test_every_case_keeps_its_recorded_decision(self):
        base = Path(tempfile.mkdtemp(prefix="guarded-auto-skills-regression-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        cases = self.DATA["cases"]
        proc = subprocess.run([sys.executable, "-B", str(TESTS / "review_runner.py"), str(PLUGIN),
                               str(base), "set-d", "untimed"], input=json.dumps(cases), text=True, capture_output=True,
                              timeout=900, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                                "HOME": str(base / "home")})
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        got = json.loads(proc.stdout)
        self.assertEqual(len(got), len(cases))
        wrong = {case["id"]: (case.get("cmd", "<parts>")[:200], case["rule"], rule) for case, rule in zip(cases, got)
                 if rule != case["rule"]}
        self.assertEqual(wrong, {})

    def test_expected_decisions_hold_except_the_named_cases(self):
        named = set()
        for case in self.DATA["cases"]:
            exp = "deny" if case["set"].startswith("loss") else case["exp"]
            with self.subTest(case=case["id"]):
                if case["id"] in self.NOT_AS_EXPECTED:
                    named.add(case["id"])
                    self.assertNotEqual(case["decision"], exp)
                else:
                    self.assertEqual(case["decision"], exp)
        self.assertEqual(named, set(self.NOT_AS_EXPECTED))
        proofs = [c for c in self.DATA["cases"] if c["set"].startswith("loss")]
        self.assertEqual(len(proofs), 70)
        self.assertEqual({c["decision"] for c in proofs if c["id"] not in self.NOT_AS_EXPECTED}, {"deny"})


class ZZPluginTreeAtEnd(unittest.TestCase):
    """Runs last (classes load in name order): the plugin tree must equal its digest from before the first test."""

    def test_plugin_tree_unchanged_since_the_first_test(self):
        self.assertIsNotNone(TREE_AT_START)
        self.assertEqual(tree_digest(PLUGIN), TREE_AT_START, "a test run left files in the plugin directory")


class Catalog(Harness):
    """tests/data/guard_catalog.json: every git command and option that loses data without asking (git 2.54 manual
    pages) and every shell construct a command can arrive through. rule rows: each stop example is refused with that
    rule; parsed rows: refused with any rule; every pass example and every example of a readme row passes, and the
    README names the readme row. tests/data/git_abbrev.json: the shortened long options real git 2.54 accepted
    (measured on git 2.54 itself); each is refused."""

    CATALOG = json.loads((TEST_DATA / "guard_catalog.json").read_text(encoding="utf-8"))
    ABBREV = json.loads((TEST_DATA / "git_abbrev.json").read_text(encoding="utf-8"))

    def setUp(self):
        super().setUp()
        for name in ("a.txt", "b.txt"):
            (self.tmp / name).write_text("x\n")

    def rule_of(self, command):
        out = self.bash(command)
        if out is None or out["hookSpecificOutput"].get("permissionDecision") != "deny":
            return None
        return re.search(r"blocked by rule ([a-z0-9-]+)", out["hookSpecificOutput"]["permissionDecisionReason"]).group(1)

    def test_catalog_shape(self):
        rows = self.CATALOG["rows"]
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        for r in rows:
            with self.subTest(row=r["id"]):
                self.assertIn(r["status"], {"rule", "parsed", "readme"})
                if r["status"] == "rule":
                    self.assertTrue(r.get("rule") and r["stop"])
                if r["status"] == "readme":
                    self.assertTrue(r.get("reason") and r.get("readme") and not r["stop"] and r["pass"])

    def test_stop_examples_are_refused(self):
        for r in self.CATALOG["rows"]:
            for command in r["stop"]:
                with self.subTest(row=r["id"], command=command):
                    rule = self.rule_of(command)
                    self.assertIsNotNone(rule, "passed")
                    if r["status"] == "rule":
                        self.assertEqual(rule, r["rule"])

    def test_pass_examples_pass(self):
        for r in self.CATALOG["rows"]:
            for command in r["pass"]:
                with self.subTest(row=r["id"], command=command):
                    self.assertIsNone(self.bash(command))

    def test_readme_names_every_not_caught_row(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for r in self.CATALOG["rows"]:
            if r["status"] == "readme":
                with self.subTest(row=r["id"]):
                    self.assertIn(r["readme"], readme)

    def test_shortened_options_git_accepts_are_refused(self):
        self.assertTrue(self.ABBREV["accepted"])
        for item in self.ABBREV["accepted"]:
            with self.subTest(command=item["command"]):
                rule = self.rule_of(item["command"])
                self.assertIsNotNone(rule, "passed")
                if item["rule"]:
                    self.assertEqual(rule, item["rule"])


class NoSystemPython(unittest.TestCase):
    """The macOS system Python (3.9) never runs in the tests: tests/_no_system_python.py puts stubs before it."""

    def test_a_launcher_lookup_of_python3_finds_the_stub_not_the_system_python(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        before = len(_no_system_python.calls())
        with _no_system_python.allowed():
            proc = subprocess.run(["sh", str(LAUNCHER)], input=json.dumps({
                "hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "nsp", "cwd": str(tmp),
                "tool_input": {"command": "ls"}}), env={"PATH": "/usr/bin:/bin", "HOME": str(tmp),
                                                       "CLAUDE_PLUGIN_DATA": str(tmp / "data")},
                capture_output=True, text=True, timeout=60)
        new = _no_system_python.calls()[before:]
        self.assertIn(["allowed", self.id(), "python3"], new)
        self.assertIn("no working Python 3.11 or newer", proc.stdout)

    def test_a_direct_start_or_an_explicit_choice_of_the_system_python_is_refused(self):
        for target in _no_system_python.SYSTEM:
            with self.subTest(target=target), _no_system_python.allowed():
                with self.assertRaises(AssertionError):
                    subprocess.run([target, "-V"], capture_output=True, timeout=60)
                with self.assertRaises(AssertionError):
                    subprocess.run(["/usr/bin/true"], env={"PATH": "/usr/bin:/bin", "GUARDED_AUTO_SKILLS_PYTHON": target},
                                   timeout=60)
        if Path("/usr/bin/python3").exists():
            self.assertIn(os.path.realpath("/usr/bin/python3"), _no_system_python.SYSTEM)

    def test_a_stub_call_without_the_tests_leave_fails_the_check(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        log = tmp / "calls.log"
        log.write_text("allowed t python3\n")
        _no_system_python.check(log)
        log.write_text("allowed t python3\nunallowed t python3.9\n")
        with self.assertRaises(AssertionError):
            _no_system_python.check(log)


if __name__ == "__main__":
    unittest.main()
