"""Tests of the skill-hint hook (hooks/hint/skill_hint.py). Standard library only.

    cd <plugin dir> && python3 -m unittest discover -s tests -v

Unit tests run the module on synthetic skill folders in a temporary directory, with expected numbers computed by
hand from the BM25 formula (not by the module). Hook tests run hooks/run_guard.sh with the "hint" argument
exactly as Claude Code does (stdin JSON, stdout answer). Nothing outside a per-test temporary directory is
written; the plugin tree is compared with its digest at the end.
"""
import hashlib
import json
import math
import os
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

sys.dont_write_bytecode = True  # importing the module must not leave __pycache__ in the plugin tree
PLUGIN = Path(__file__).resolve().parent.parent
LAUNCHER = PLUGIN / "hooks" / "run_guard.sh"
sys.path.insert(0, str(PLUGIN / "hooks" / "hint"))
import skill_hint as H  # noqa: E402

# A task for live-archive-repair; the hook shows exactly this skill for both languages.
ARCHIVE_EN = ("The events.parquet file that our ingestion daemon appends to every 5 minutes has a gap for March 3–5. "
              "I have a backfill CSV — patch those rows into the file without breaking the running daemon or the "
              "derived columns.")
ARCHIVE_RU = ("В файле events.parquet, который наш демон приёма дописывает каждые 5 минут, дыра за 3–5 марта. У меня "
              "есть CSV для дозаливки — вставь эти строки в файл, не сломав работающий демон и производные колонки.")
MARKER = "zq-private-marker-7f3a"
TREE_AT_START = None


def tree_digest(root):
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()
                       and not (p.relative_to(root).parts[:2] == ("tests", "__pycache__"))):
        h.update(str(path.relative_to(root)).encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


def setUpModule():
    global TREE_AT_START
    TREE_AT_START = tree_digest(PLUGIN)


def make_skills(root, skills):
    """skills: name -> {"SKILL.md": text, "SKILL.ru.md": text (optional)}."""
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text('{"name": "x"}', encoding="utf-8")
    for name, files in skills.items():
        (root / "skills" / name).mkdir(parents=True)
        for fname, text in files.items():
            (root / "skills" / name / fname).write_text(text, encoding="utf-8")
    return root / "skills"


class Case(unittest.TestCase):
    """Assertion first, parsing second: an exception from the module or unparsable hook output is a FAILED
    assertion naming the cause, not an ERROR (a mutant must be killed by an assertion, not crash the test)."""

    def call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self.fail(f"{fn.__name__} raised {exc!r}")

    def expect_error(self, kind, fn, *args):
        try:
            fn(*args)
        except kind as exc:
            return exc
        except Exception as exc:  # noqa: BLE001
            self.fail(f"{fn.__name__} raised {exc!r}, expected {kind.__name__}")
        self.fail(f"{fn.__name__} did not raise {kind.__name__}")

    def parse(self, out):
        self.assertTrue(out.strip(), "the hook gave no answer")
        try:
            value = json.loads(out)
        except ValueError:
            self.fail(f"the hook answer is not JSON: {out[:200]!r}")
        self.assertIsInstance(value, dict, out[:200])
        return value

    def rows_of(self, path):
        self.assertTrue(path.is_file(), f"{path.name} was not written")
        return [self.parse(line) for line in path.read_text().splitlines()]

    def score(self, rows, name):
        found = {r[0]: r[1] for r in rows}
        self.assertIn(name, found)
        return found[name]


class Text(Case):
    def test_features_table(self):
        self.assertEqual(self.call(H.features, "Ёлка x-y_z ab abc"),
                         ["_елк", "елка", "лка_", "_x_", "_y_", "_z_", "_ab_", "_abc", "abc_"])
        self.assertEqual(self.call(H.features, "TEST"), ["_tes", "test", "est_"])
        self.assertEqual(self.call(H.features, "ﬁve"), ["_fiv", "five", "ive_"])  # NFKC folds the ligature
        self.assertEqual(self.call(H.features, ""), [])

    def test_language_table(self):
        for text, lang in (("abc", "en"), ("абв", "ru"), ("ab аб", "en"), ("", "en"), ("жираф test", "ru"),
                           ("make test-all запусти", "en"), ("make запусти полный набор", "ru"), ("runs зап", "en"), ("run запуск", "ru")):
            self.assertEqual(self.call(H.language, text), lang, text)

    def test_fields_split_description_and_stop_at_blank_line(self):
        text = ("---\nname: aa\ndescription: \"Use for zebr. Do not use for lion. Also okapi.\"\n---\n\n"
                "**When to use:** first\nsecond\n\nthird\n\n**When not to use:** kiwi\n")
        use, avoid = self.call(H.skill_fields, text, "en", "aa-bb")
        self.assertEqual(use, "aa bb Use for zebr. Also okapi. first second")
        self.assertEqual(avoid, "Do not use for lion. kiwi")

    def test_russian_markers(self):
        text = "**Когда применять:** жираф\n\n**Когда не применять:** лев\n"
        self.assertEqual(self.call(H.skill_fields, text, "ru", "cc"), ("cc жираф", "лев"))
        self.assertEqual(self.call(H.skill_fields, text, "en", "cc"), ("cc", ""))

    def test_plugin_root_found_by_marker(self):
        self.assertEqual(self.call(H.plugin_root), PLUGIN)
        with tempfile.TemporaryDirectory() as tmp:
            deep = Path(tmp) / "a" / "b"
            deep.mkdir(parents=True)
            self.expect_error(FileNotFoundError, H.plugin_root, deep)


class Scoring(Case):
    """Two skills; every field has the average length of its kind, so the BM25 length factor is exactly k1."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills-hint-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.skills = make_skills(self.tmp, {
            "aa": {"SKILL.md": "**When to use:** zebr\n\n**When not to use:** lion\n"},
            "bb": {"SKILL.md": "**When to use:** lion\n\n**When not to use:** kiwi\n"},
        })

    def test_bm25_numbers_by_hand(self):
        lang, rows = self.call(H.rank, "zebr lion", self.skills)
        self.assertEqual(lang, "en")
        ln2, ln12 = math.log(2), math.log(1.2)  # idf for df = 1 and df = 2 of N = 2
        total = 2.2 * (3 * ln2 + 3 * ln12)      # six query features, each idf * (k1 + 1)
        expected = {"aa": (3 * ln2 / total, 3 * ln2, 3 * ln12), "bb": (3 * ln12 / total, 3 * ln12, 0.0)}
        self.assertEqual([r[0] for r in rows], ["aa", "bb"])
        for name, score, use, avoid in rows:
            for got, want in zip((score, use, avoid), expected[name]):
                self.assertAlmostEqual(got, want, places=12, msg=name)

    def test_unseen_features_lower_the_score(self):
        _, rows = self.call(H.rank, "zebr qqqq", self.skills)
        ln2, ln6 = math.log(2), math.log(6)  # unseen feature: idf with df = 0
        self.assertAlmostEqual(self.score(rows, "aa"), 3 * ln2 / (2.2 * (3 * ln2 + 3 * ln6)), places=12)

    def test_threshold_boundary_is_inclusive(self):
        _, rows = self.call(H.rank, "zebr lion", self.skills)
        score_bb = self.score(rows, "bb")
        self.assertEqual(self.call(H.select, rows, score_bb), ["aa", "bb"])
        self.assertEqual(self.call(H.select, rows, math.nextafter(score_bb, 1.0)), ["aa"])

    def test_when_not_to_use_vetoes(self):
        _, rows = self.call(H.rank, "lion lion", self.skills)
        self.assertEqual(self.call(H.select, rows, 0.0), ["bb"])   # aa matches only its "not to use" field
        _, rows = self.call(H.rank, "kiwi", self.skills)
        self.assertEqual(self.call(H.select, rows, 0.0), [])       # nothing matches "use"; zero is not shown either

    def test_veto_when_avoid_equals_use(self):
        rows = [("aa", 0.5, 1.0, 1.0), ("bb", 0.4, 1.0, 0.999)]
        self.assertEqual(self.call(H.select, rows, 0.0), ["bb"])

    def test_at_most_three_best_first_ties_by_name(self):
        tmp = self.tmp / "four"
        skills = make_skills(tmp, {n: {"SKILL.md": "**When to use:** zebr\n\n**When not to use:** kiwi\n"}
                                   for n in ("dd", "bb", "cc", "aa")})
        _, rows = self.call(H.rank, "zebr", skills)
        self.assertEqual([r[0] for r in rows], ["aa", "bb", "cc", "dd"])
        self.assertEqual(self.call(H.select, rows, 0.0), ["aa", "bb", "cc"])

    def test_short_prompt_and_length_limit(self):
        self.assertEqual(self.call(H.suggest, "zebr  zeb r", 0.0, self.skills), [])          # 10 non-space characters
        self.assertEqual(self.call(H.suggest, "zebr zebr zebr", 0.0, self.skills), ["aa"])   # 12 non-space characters
        filler = "x " * (H.MAX_PROMPT_CHARS // 2)
        self.assertEqual(self.call(H.suggest, filler + "zebr", 0.0, self.skills), [])        # past the limit: ignored
        self.assertEqual(self.call(H.suggest, "zebr " + filler, 0.0, self.skills), ["aa"])

    def test_russian_file_and_fallback_to_english_file(self):
        tmp = self.tmp / "ru"
        skills = make_skills(tmp, {
            "cc": {"SKILL.md": "**When to use:** okapi\n", "SKILL.ru.md": "**Когда применять:** жираф\n"},
            "dd": {"SKILL.md": "**When to use:** жираф носорог\n"},
            "ee": {"SKILL.md": "**When to use:** okapi\n", "SKILL.ru.md": "**Когда применять:** слон\n"},
        })
        self.assertEqual(self.call(H.suggest, "жираф жираф жираф", 0.0, skills), ["cc", "dd"])
        self.assertEqual(self.call(H.suggest, "носорог носорог", 0.0, skills), ["dd"])  # 14 non-space
        self.assertEqual(self.call(H.suggest, "okapi okapi okapi", 0.0, skills), ["cc", "ee"])

    def test_theta_file(self):
        folder = self.tmp / "theta"
        folder.mkdir()
        for value, ok in ((0.0978, True), (0.0, True), (1.0, True), (1.5, False), (-0.1, False)):
            (folder / "threshold.json").write_text(json.dumps({"theta": value}))
            if ok:
                self.assertEqual(self.call(H.load_theta, folder), value)
            else:
                self.expect_error(ValueError, H.load_theta, folder)
        shipped = json.loads((PLUGIN / "hooks" / "hint" / "threshold.json").read_text(encoding="utf-8"))
        self.assertEqual(shipped["theta"], 0.1389)  # calibrated on a tuning set of prompts not in the release


class Edges(Case):
    """Edge cases of the hint module: scores by hand, prompt length limits, front matter, skill folders, ties and
    the off switch."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills-hint-edge-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_length_normalization_by_hand(self):
        # aa: "use" = _aa_ + 3 grams of zebr (length 4); bb: _bb_ + okapi (4) + lion (3) (length 8); avgdl = 6.
        skills = make_skills(self.tmp, {"aa": {"SKILL.md": "**When to use:** zebr\n"},
                                        "bb": {"SKILL.md": "**When to use:** okapi lion\n"}})
        scores = self.call(H.rank, "zebr", skills)
        self.assertAlmostEqual(self.score(scores[1], "aa"), 1 / 1.9, places=12)   # k1*(1-b+b*4/6) = 0.9 -> 2.2/(1+0.9)/2.2
        scores = self.call(H.rank, "lion", skills)
        self.assertAlmostEqual(self.score(scores[1], "bb"), 1 / 2.5, places=12)   # k1*(1-b+b*8/6) = 1.5

    def test_prompt_features_count_once(self):
        skills = make_skills(self.tmp, {"aa": {"SKILL.md": "**When to use:** zebr\n\n**When not to use:** lion\n"},
                                        "bb": {"SKILL.md": "**When to use:** lion\n\n**When not to use:** kiwi\n"}})
        once = self.score(self.call(H.rank, "zebr qqqq", skills)[1], "aa")
        twice = self.score(self.call(H.rank, "zebr zebr qqqq", skills)[1], "aa")
        ln2, ln6 = math.log(2), math.log(6)
        self.assertAlmostEqual(once, 3 * ln2 / (2.2 * (3 * ln2 + 3 * ln6)), places=12)
        self.assertAlmostEqual(twice, once, places=12)

    def test_prompt_without_features_scores_zero(self):
        skills = make_skills(self.tmp, {"aa": {"SKILL.md": "**When to use:** zebr\n"}})
        lang, rows = self.call(H.rank, "!!! --- ???", skills)
        self.assertEqual((lang, rows), ("en", [("aa", 0.0, 0.0, 0.0)]))
        self.assertIs(type(rows[0][1]), float)

    def test_prompt_length_boundaries(self):
        skills = make_skills(self.tmp, {"aa": {"SKILL.md": "**When to use:** zebr\n"}})
        self.assertEqual(self.call(H.suggest, "zebr zebr zeb", 0.0, skills), [])        # 11 non-space characters
        self.assertEqual(self.call(H.suggest, "zebr zebr zebr", 0.0, skills), ["aa"])   # 12
        head = "y" * (H.MAX_PROMPT_CHARS - 5) + " "                           # 3996 characters
        self.assertEqual(H.MAX_PROMPT_CHARS, 4000)
        self.assertEqual(self.call(H.rank, head + "zebr", skills), self.call(H.rank, head + "zebr" + "lion", skills))
        self.assertNotEqual(self.call(H.rank, head + "zebr", skills), self.call(H.rank, head + "zeb", skills))

    def test_frontmatter_edges(self):
        cases = (
            ("---\nname: a\ndescription: plain text\n---\nbody", "plain text"),
            ("---\nname: a\ndescription: 'single quoted'\n---\n", "single quoted"),
            ("---\ndescription: \"mismatched'\n---\n", "\"mismatched'"),
            ("---\ndescription: \"\n---\n", "\""),
            ("---\ndescription: \"\"\n---\n", ""),
            ("---\ndescription: x\n", ""),                               # frontmatter never closed
            ("---\nname: a\n---\ndescription: body\n", ""),             # no description in frontmatter
            ("intro\ndescription: body text\n---\nmore\n", ""),          # no frontmatter at all
        )
        for text, want in cases:
            self.assertEqual(self.call(H._description, text), want, text)

    def test_folder_without_skill_file_is_ignored_and_empty_set_refused(self):
        skills = make_skills(self.tmp, {"aa": {"SKILL.md": "**When to use:** zebr\n"}})
        (skills / "not-a-skill").mkdir()
        self.assertEqual(sorted(self.call(H.load_skills, skills, "en")), ["aa"])
        empty = self.tmp / "empty"
        empty.mkdir()
        exc = self.expect_error(FileNotFoundError, H.load_skills, empty, "en")
        self.assertEqual(str(exc), "no skills found")

    def test_default_skills_folder_is_the_plugins(self):
        self.assertEqual(self.call(H.rank, ARCHIVE_EN), self.call(H.rank, ARCHIVE_EN, PLUGIN / "skills"))

    def test_prompt_with_little_information_still_scores(self):
        # the only prompt feature "_ab_" is in both skills: S(q) = 2.2*ln(1.2) = 0.40 < 1
        skills = make_skills(self.tmp, {"aa": {"SKILL.md": "**When to use:** ab\n"},
                                        "bb": {"SKILL.md": "**When to use:** ab zebr\n"}})
        scores = self.call(H.rank, "ab", skills)
        self.assertAlmostEqual(self.score(scores[1], "aa"), 1 / (1 + 1.2 * (0.25 + 0.75 * 2 / 3.5)), places=12)

    def test_equal_scores_are_ordered_by_name_only(self):
        skills = make_skills(self.tmp, {"bb": {"SKILL.md": "**When to use:** zebr\n\n**When not to use:** kiwi\n"},
                                        "aa": {"SKILL.md": "**When to use:** zebr\n\n**When not to use:** lion\n"}})
        for prompt in ("zebr lion", "zebr kiwi"):  # "not to use" scores differ, "use" scores are equal
            rows = self.call(H.rank, prompt, skills)[1]
            self.assertEqual(len(rows), 2, prompt)
            self.assertEqual(rows[0][1], rows[1][1], prompt)
            self.assertEqual([r[0] for r in rows], ["aa", "bb"], prompt)

    def test_module_is_off_without_the_setting(self):
        import contextlib
        import io
        old = {k: os.environ.get(k) for k in ("GUARDED_AUTO_SKILLS_HINTS", "GUARDED_AUTO_SKILLS_MODE")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in old.items()])
        os.environ.pop("GUARDED_AUTO_SKILLS_MODE", None)
        event = {"hook_event_name": "UserPromptSubmit", "prompt": ARCHIVE_EN}
        for value, shown in ((None, False), ("off", False), (" on", False), ("on", True), ("ON", True)):
            if value is None:
                os.environ.pop("GUARDED_AUTO_SKILLS_HINTS", None)
            else:
                os.environ["GUARDED_AUTO_SKILLS_HINTS"] = value
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.call(H.handle, event)
            self.assertEqual(bool(buffer.getvalue()), shown, value)
        os.environ["GUARDED_AUTO_SKILLS_HINTS"] = "on"
        for mode, shown in (("off", False), (" OFF ", False), ("enforce", True), ("shadow", True)):
            os.environ["GUARDED_AUTO_SKILLS_MODE"] = mode  # the module's own check, behind the launcher's
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.call(H.handle, event)
            self.assertEqual(bool(buffer.getvalue()), shown, mode)

    def test_default_data_dir(self):
        old = {k: os.environ.get(k) for k in ("CLAUDE_PLUGIN_DATA", "XDG_STATE_HOME", "HOME")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in old.items()])
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        os.environ.pop("XDG_STATE_HOME", None)
        os.environ["HOME"] = str(self.tmp)
        self.assertEqual(self.call(H._data_dir), self.tmp / ".local" / "state" / "guarded-auto-skills")
        os.environ["XDG_STATE_HOME"] = str(self.tmp / "x")
        self.assertEqual(self.call(H._data_dir), self.tmp / "x" / "guarded-auto-skills")
        os.environ["CLAUDE_PLUGIN_DATA"] = str(self.tmp / "d")
        self.assertEqual(self.call(H._data_dir), self.tmp / "d")


class HintHook(Case):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills-hint-hook-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        self.home = self.tmp / "home"
        self.home.mkdir()

    def run_hint(self, prompt, launcher=LAUNCHER, event="UserPromptSubmit", **extra):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home),
               "CLAUDE_PLUGIN_ROOT": str(launcher.parent.parent), "CLAUDE_PLUGIN_DATA": str(self.data),
               "GUARDED_AUTO_SKILLS_PYTHON": sys.executable, "GUARDED_AUTO_SKILLS_HINTS": "on"}
        env.update(extra)
        env = {k: v for k, v in env.items() if v is not None}
        proc = subprocess.run(["/bin/sh", str(launcher), "hint"], text=True, capture_output=True, env=env, timeout=60,
                              input=json.dumps({"hook_event_name": event, "session_id": "t", "prompt": prompt},
                                               ensure_ascii=False))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def context(self, out):
        value = self.parse(out)
        self.assertEqual(set(value), {"hookSpecificOutput"}, out)
        self.assertEqual(value["hookSpecificOutput"].get("hookEventName"), "UserPromptSubmit", out)
        context = value["hookSpecificOutput"].get("additionalContext")
        self.assertIsInstance(context, str, out)
        self.assertIn("): ", context)
        return context

    def names(self, out):
        return [p.strip().rstrip(".") for p in self.context(out).split("): ", 1)[1].split(",")]

    def test_own_task_gets_its_skill_in_both_languages(self):
        # named first; a second skill about writers of the same live file may follow
        for prompt in (ARCHIVE_EN, ARCHIVE_RU):
            self.assertEqual(self.names(self.run_hint(prompt))[0], "guarded-auto-skills:live-archive-repair", prompt)

    def test_hint_names_only_shipped_skills(self):
        shipped = {p.name for p in (PLUGIN / "skills").iterdir() if (p / "SKILL.md").is_file()}
        for name in self.names(self.run_hint(ARCHIVE_EN)):
            self.assertIn(name.split(":", 1)[1], shipped)

    def counting_python(self):
        """A stand-in interpreter: records every start in a counter file, then runs the real Python."""
        counter = self.tmp / "python-starts"
        folder = self.tmp / "fakebin"
        folder.mkdir()
        fake = folder / "python3"
        fake.write_text(f'#!/bin/sh\necho start >> "{counter}"\nexec "{sys.executable}" "$@"\n')
        fake.chmod(0o755)
        return fake, counter

    def test_hints_are_off_by_default_and_start_no_python(self):
        fake, counter = self.counting_python()
        routes = ({"GUARDED_AUTO_SKILLS_PYTHON": str(fake)},                                   # explicit interpreter
                  {"GUARDED_AUTO_SKILLS_PYTHON": None, "PATH": f"{fake.parent}:/bin"})         # chosen from PATH
        for route in routes:
            for value in (None, "", "off", "OFF", "1", "yes", "true", " on"):
                out = self.run_hint(ARCHIVE_EN, GUARDED_AUTO_SKILLS_HINTS=value, **route)
                self.assertEqual(out, "", (route, value))
            self.assertEqual(self.run_hint(ARCHIVE_EN, GUARDED_AUTO_SKILLS_MODE="off", **route), "")
            self.assertFalse(counter.exists(), f"Python was started with hints off ({route})")
            self.assertFalse(self.data.exists(), "the data directory was created with hints off")
        for value in ("on", "ON", "On"):
            self.assertEqual(self.names(self.run_hint(ARCHIVE_EN, GUARDED_AUTO_SKILLS_HINTS=value,
                                                      GUARDED_AUTO_SKILLS_PYTHON=str(fake)))[0],
                             "guarded-auto-skills:live-archive-repair", value)
        self.assertGreaterEqual(len(counter.read_text().splitlines()), 3)  # the counter does see real starts

    def test_other_events_get_nothing(self):
        self.assertEqual(self.run_hint(ARCHIVE_EN, event="PreToolUse"), "")
        self.assertEqual(self.run_hint("hi"), "")

    def test_prompt_is_not_written_anywhere(self):
        prompt = ARCHIVE_EN + " " + MARKER
        self.assertNotEqual(self.run_hint(prompt), "")
        files = sorted(p for p in self.data.rglob("*") if p.is_file())
        # GUARDED_AUTO_SKILLS_PYTHON is set, so nothing is pinned, and no bytecode is written: nothing appears
        self.assertEqual(files, [])
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        for path in files:
            blob = path.read_bytes()
            self.assertNotIn(MARKER.encode(), blob, path)
            self.assertNotIn(digest.encode(), blob, path)

    def copy_plugin(self):
        copy = self.tmp / "plugin"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        return copy

    def test_exact_context_text(self):
        out = self.parse(self.run_hint(ARCHIVE_EN))
        self.assertEqual(out, {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
            "Skills that may fit this prompt (keyword match against each skill's \"When to use\", no model; open one "
            "only if it really applies): guarded-auto-skills:live-archive-repair."}})
        rows = [("aa", 0.9, 1.0, 0.0), ("bb", 0.8, 1.0, 0.0)]
        self.assertEqual(self.call(H.select, rows, 0.5), ["aa", "bb"])

    def test_exact_context_text_with_two_hints(self):
        prompt = ("Закоммить то, что у нас уже есть. Параллельно идёт длинный прогон тестов, так что "
                  "аккуратно с тем, что попадёт в коммит.")  # a task for git-parallel-sessions (RU)
        context = self.context(self.run_hint(prompt))
        self.assertTrue(context.endswith("applies): guarded-auto-skills:git-parallel-sessions, "
                                         "guarded-auto-skills:open-first-result-of-long-run."), context)

    def test_each_failure_is_its_own_diagnostic_line(self):
        copy = self.copy_plugin()
        shutil.rmtree(copy / "skills")
        for _ in range(2):
            self.run_hint(ARCHIVE_EN, launcher=copy / "hooks" / "run_guard.sh")
        rows = self.rows_of(self.data / "skill_hint_diagnostics.jsonl")
        self.assertEqual([row.get("where") for row in rows], ["load_skills", "load_skills"])

    def test_missing_skills_folder_is_visible_in_diagnostics(self):
        copy = self.copy_plugin()
        shutil.rmtree(copy / "skills")
        self.assertEqual(self.run_hint(ARCHIVE_EN + " " + MARKER, launcher=copy / "hooks" / "run_guard.sh"), "")
        rows = self.rows_of(self.data / "skill_hint_diagnostics.jsonl")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].get("kind"), rows[0].get("error_type"), rows[0].get("where")),
                         ("skill_hint_error", "FileNotFoundError", "load_skills"))
        self.assertEqual(set(rows[0]), {"at", "kind", "error_type", "where"})

    def test_broken_threshold_is_visible_in_diagnostics(self):
        copy = self.copy_plugin()
        (copy / "hooks" / "hint" / "threshold.json").write_text('{"theta": 7}')
        self.assertEqual(self.run_hint(ARCHIVE_EN, launcher=copy / "hooks" / "run_guard.sh"), "")
        rows = self.rows_of(self.data / "skill_hint_diagnostics.jsonl")
        self.assertEqual([(r.get("error_type"), r.get("where")) for r in rows], [("ValueError", "load_theta")])

    def test_without_plugin_data_the_state_directory_is_used(self):
        copy = self.copy_plugin()
        shutil.rmtree(copy / "skills")
        state = self.tmp / "state"
        self.run_hint("x" * 20, launcher=copy / "hooks" / "run_guard.sh", CLAUDE_PLUGIN_DATA=None,
                      XDG_STATE_HOME=str(state))
        self.assertTrue((state / "guarded-auto-skills" / "skill_hint_diagnostics.jsonl").is_file())

    def test_no_python_reports_hints_off_not_guard_down(self):
        self.assertFalse(Path("/bin/python3").exists())
        out = self.run_hint(ARCHIVE_EN, PATH="/bin", GUARDED_AUTO_SKILLS_PYTHON=None)
        message = self.parse(out).get("systemMessage", "")
        self.assertTrue(message.startswith("guarded-auto-skills skill hints are off: "), message)
        self.assertNotIn("NOT protecting", message)
        row = self.rows_of(self.data / "launcher_failures.jsonl")[-1]
        self.assertEqual((row.get("hook"), row.get("kind")), ("skill_hint.py", "no_working_python"))

    def test_guard_and_hint_are_both_registered_on_prompts(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        commands = [[h["command"]] + h["args"] for g in hooks["hooks"]["UserPromptSubmit"] for h in g["hooks"]]
        self.assertEqual(commands, [["sh", "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh"],
                                    ["sh", "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh", "hint"]])


class EverydayHeldOut(Case):
    """tests/data/hints_everyday_heldout.json: 40 everyday held-out prompts for hints (20 EN,
    20 RU), held out (the hint texts and threshold are never tuned on them). Each prompt keeps the hint it had when
    the set was frozen, and the README states the number of prompts that get any hint."""

    DATA = json.loads((PLUGIN / "tests" / "data" / "hints_everyday_heldout.json").read_text(encoding="utf-8"))

    def test_hints_on_everyday_prompts_match_the_frozen_measurement(self):
        theta = H.load_theta()
        self.assertEqual(theta, self.DATA["theta"])
        got = {p["id"]: self.call(H.suggest, p["prompt"], theta) for p in self.DATA["prompts"]}
        self.assertEqual(got, {p["id"]: p["hinted"] for p in self.DATA["prompts"]})
        hinted = sum(1 for p in self.DATA["prompts"] if p["hinted"])
        self.assertEqual((len(self.DATA["prompts"]), hinted), (40, self.DATA["hinted"]))
        readme = (PLUGIN.parent / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"{hinted} of 40 ({100 * hinted / 40:g}%) got a\nhint", readme)
        en = sum(1 for p in self.DATA["prompts"] if p["hinted"] and p["lang"] == "en")
        self.assertIn(f"| {en}/20 | {hinted - en}/20 |", readme)


class EverydayHintsOfTheReminderSet(Case):
    """tests/data/heldout_reminders_and_hints.json: its 30 everyday prompts for hints, held out like the
    set above. Each keeps the hints it had when the set was frozen; the README states how many got any hint."""

    DATA = json.loads((PLUGIN / "tests" / "data" / "heldout_reminders_and_hints.json").read_text(encoding="utf-8"))

    def test_hints_on_everyday_prompts_match_the_frozen_measurement(self):
        theta = H.load_theta()
        got = {p["id"]: self.call(H.suggest, p["prompt"], theta) for p in self.DATA["everyday_hints"]}
        self.assertEqual(got, {p["id"]: p["hinted"] for p in self.DATA["everyday_hints"]})
        hinted = sum(1 for p in self.DATA["everyday_hints"] if p["hinted"])
        self.assertEqual((len(got), hinted), (30, 4))
        readme = (PLUGIN.parent / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"of the 30 everyday hint prompts of the reminder set "
                      f"(`plugin/tests/data/heldout_reminders_and_hints.json`), {hinted} got a hint",
                      " ".join(readme.split()))


class ZZHintTreeAtEnd(unittest.TestCase):
    def test_plugin_tree_unchanged(self):
        self.assertIsNotNone(TREE_AT_START)
        self.assertEqual(tree_digest(PLUGIN), TREE_AT_START, "a hint test left files in the plugin directory")


if __name__ == "__main__":
    unittest.main()
