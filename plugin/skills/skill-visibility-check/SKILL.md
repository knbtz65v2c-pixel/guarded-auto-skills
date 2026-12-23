---
name: skill-visibility-check
description: Check that a Claude Code skill is visible in sessions started from different folders and opens on its own task. Use after adding or editing a skill in a skills folder, when setting up ~/.claude/skills or .claude/skills, and on questions like "does Claude see the skill", "why doesn't the skill trigger", "in which folders is the skill available".
---

# Checking skill visibility and triggering

**When to use:** a skill was added or changed; the place skills are connected from is changing; there is
doubt that a skill is visible or opens.
Typical requests: my new skill doesn't show up in the list; the skill never gets invoked; the skill loads in one repo but not in another; is SKILL.md picked up from the home skills directory; is the skill visible from a subfolder with its own git repo; a plugin skill is listed with a prefix; the skill opens on unrelated prompts; test whether a skill triggers on its task; an imported instructions file is not loaded in a subfolder.

**When not to use:** an ordinary project file that is not connected as a skill; the content of a skill rather
than its visibility; the makeup of the catalogue — which skills are needed, how to collect and extend them
(that is selection and collection, not visibility). Nor fog, weather, driving conditions, photography or personal abilities.

**Instrument.** `check.py` next to this file runs a short `claude -p` session and reads its events, not the
model's answer:

- `visible` — the `skills` list from the session's start event; the pattern is matched against the full
  listed name, prefix included (a skill installed by a plugin may be listed as `<plugin>:<skill>`; to check
  it, write the prefix into the pattern, e.g. `'^<plugin>:<name>$'` — a bare `'^<name>$'` finds only a
  same-named local skill);
- `trigger` — whether there was a call to the `Skill` tool with the skill's name.

One rule for names in `visible`, `trigger` and `batch.py`: the name is compared exactly as the session
reports it, prefix included, and is never stripped. In every command below `<name>` is the skill's full name —
for a skill installed by a plugin, with its `<plugin>:` prefix.

Only the `Skill` and `Read` tools are available in the check session; the instrument verifies that the
session's tool set is exactly these two (any other tool, including MCP tools, or a missing `Skill` counts as
the restriction not applying) and otherwise refuses with `INSTRUMENT BROKEN: <msg>` and exit code 3; a
session that times out is refused the same way.

Side effects: every probe is one `claude -p` session — a model call over the network (usage cost) and a
session transcript that Claude Code writes into its projects directory (`~/.claude/projects/…`); a batch
of N tasks is N such sessions. `batch.py` writes its result file to the path given as an argument.

Output: `visible` prints the lines `folder=<f>` and `skills_total=<n> matched=<m> [names]`; `trigger` prints
`folder=`, `task=`, `tool_calls=`, then `OPENED` or `NOT OPENED`.

**Steps:**

1. **Calibrate the instrument** — at the start of every check:
   - `python3 check.py visible <folder without project skills> probe-nonexistent` → `matched=0`;
   - `python3 check.py trigger <folder> <name> "Use the skill <name>"` → `OPENED`;
   - `python3 check.py trigger <folder> <name> "Answer with one word: ok"` → `NOT OPENED`.

   The calibration tasks are these exact strings in every language version of this skill: they are the
   instrument's input and must not depend on the language of the instructions.

   No match — the instrument is broken; do not go further.

   Runs in parallel — print each result as one line with a label: multi-line output gets interleaved, and an
   answer cannot be attributed to its run.
2. **Visibility** — `python3 check.py visible <folder> '^<name>$'` from three places: the project root, a
   nested folder with its own git repository, a folder outside the project. The expectation in each place is
   set by the level at which the skill is connected: where the skill must be visible by its level —
   `matched=1`, where it need not be — `matched=0`. A skill connected for all sessions (the home profile's
   skills directory, `~/.claude/skills`) must be visible in all three places; a skill connected by one
   project (the skills directory inside its repository) — from the root of that project and its
   subfolders, but not from a nested folder with its own repository and not from a folder outside the
   project. A failure is a mismatch with the expectation, not `matched=0` by itself.
3. **Triggering** — from the folder farthest from the connection point where step 2 gave `matched=1` (for a
   skill for all sessions — a folder outside the project):
   - `trigger` with the task the skill is written for → `OPENED`;
   - `trigger` with an unrelated task → `NOT OPENED`.

   Did not open — rewrite the `description` (for a skill meant for explicit invocation only, `NOT OPENED`
   on the task is the expected outcome; do not rewrite the description because of it): name the situations
   and words by which such a task is recognised. Re-check on a NEW wording of the task, not on the one the
   description was tuned to.
4. **Many skills at once** — `python3 batch.py <tasks.json> <folder> <result.jsonl> 6` (tasks file:
   `{"positive": [{"name": "<skill>", "task": "<task>"}], "negative": ["<task>"]}`). The tasks are written by
   someone who has NOT read the skill descriptions (a separate subagent working from the source materials),
   otherwise the measurement is fitted to the descriptions. The result separates `own` (its own skill
   opened), `NEIGHBOUR` (only a neighbouring skill opened), `NONE` (none opened) — record a neighbouring
   skill separately: sometimes it is the right choice. Unrelated tasks come out as `clean` or `FALSE`, a
   broken run as `INSTRUMENT`; the last line is `TOTAL {...}`.
5. **One run of a task is not a verdict on the skill.** The session outcome changes from run to run; give
   the verdict "the skill does not trigger" over several runs or several wordings.
6. **A large file imported into CLAUDE.md** is the same visibility question. Run `claude -p` from the
   project root, from each subfolder and from the home directory, with three controls: a fragment from the
   beginning of the file, a fragment from deep inside it (a table or a distant section), a line that is not
   in the file; exit code 1 on any failure (the expectation in each place follows the level at which the
   file is connected, as in step 2: an import in one project's CLAUDE.md is not visible from the home
   directory — that is not a failure). Limitations:
   - controls from the beginning of the file do not prove the whole file was loaded — read distant sections
     as a file;
   - if the same text reaches sessions by two routes (for example, one CLAUDE.md copies it and another
     imports the file), each route is a separate copy: visibility through one does not prove the other.

**How to check it worked:** step 2 — in each of the three places the outcome matched what the skill's
connection level promises (`matched=1` where the skill must be visible, `matched=0` where it need not be);
step 3 — `OPENED` and `NOT OPENED` where expected; step 6 — exit code 0, and the imported file that was
checked is named.
