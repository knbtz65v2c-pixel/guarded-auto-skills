# Changelog

All notable changes to guarded-auto-skills are listed here. Versions follow semantic versioning.

## 0.1.4 — 2027-01-01

### Changed
- Each hook registration is one literal shell command: `/bin/sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh"` with an optional mode word, instead of the shell `case` test of 0.1.3. The change is made so that the plugin directory's validator can follow the launcher path; `claude plugin validate --strict` passes locally, the directory itself has not yet checked 0.1.4.
- The Bash PreToolUse hook sets `"onFailure": "block"`: when its launcher cannot be started, Claude Code 2.1.295 or newer refuses the command. The launcher-unavailable line that 0.1.3 printed is gone; Claude Code reports the failed hook itself.
- The `detection-report` skill no longer has an `allowed-tools` line: the skill grants no tool permission of its own, and the report command follows Claude Code's ordinary permission rules and may require approval. The plugin directory accepts `allowed-tools` beyond Read, Grep, Glob and LS only from verified publishers.
- The `guard-blocked-command` skill names the ways of slipping past the guard in words instead of as literal command forms; the plugin directory read the literal forms as a download-and-run command. The instruction itself is unchanged.
- Claude Code 2.1.295 or newer is now required (was 2.1.94): older versions do not support `onFailure`, and there a launcher that cannot be started would not refuse the command. Update Claude Code before installing 0.1.4.

### Fixed
- A command the guard cannot read to the end (length, word count, nesting or two seconds of reading) is judged by a shorter check. In 0.1.3 and earlier that check refused fewer commands than the full reading, so some dangerous commands past a reading limit were not refused. It now also reads the text with quoting taken away and refuses an unread command that runs code through a shell, PowerShell, an interpreter, awk, `osascript`, `eval`, `source` or a command substitution used as a command. It remains a word-based heuristic, not the full reading: it refuses all 8 495 commands that regression sets A to D record as refused (217 of them were not refused before); other spellings are not covered by that check.
- Reading a long command split the same text into words up to seven times; it is now split once per mode, about three times faster for a command of 99 000 characters. Close to the two-second limit this changed which rule named a refusal.

### Removed
- The `network` field of `plugin.json`. Claude Code does not read it, and the plugin directory accepts it only from verified publishers.

### Tests
- The tests no longer depend on the path of the temporary folder: paths put into command text are quoted, the regression sets keep their project under a temporary folder with a plain path, and the README rule-table test keeps the home folder outside the working folder.
- The regression-set tests read each case with a reading time of an hour (`review_runner.py … untimed`), so the rule of a case no longer depends on how busy the machine is; the limits of length, word count and nesting still apply. A new test checks the shorter check itself against every refused case of the four sets, and padded commands through the launcher.
- The full suite has 242 tests (`python3.11 -B -m unittest discover -s tests`). Measured on one macOS machine, one full run each: all pass on Python 3.11 and 3.14, both with the default temporary folder and with a temporary folder whose path holds a space and lies outside /tmp, /var/tmp and /var/folders. `claude plugin validate --strict` passes for `./plugin` and `.` (Claude Code 2.1.358). Not tested: Linux, and Claude Code versions before 2.1.358.

## 0.1.3 — 2027-01-01

### Fixed
- Use fixed shell-form hook registrations with a quoted exported plugin-root variable, preserving JSON as data for the launcher. Missing or unusable launcher roots produce a diagnostic, and Bash PreToolUse refuses the command when the launcher cannot be located.
- In enforce mode, an internal failure while analysing a Bash command yields a refusal rather than a silent permission to proceed. Shadow and off modes retain their intended behaviour; interpreter startup failures remain a separate availability boundary.
- Control-catalog diagnostics no longer record absolute installation paths.
- Skill-hint diagnostics reject final-component symbolic links, hard links and nonregular files without blocking the user's prompt. The configured parent data directory remains trusted.

### Changed
- Generalized the terminology in the panel-as-instrument skill. Skill-hint results on the held-out sets are unchanged.

### Tests
- Strengthened regression and mutation checks for the four changes and added manifest version-consistency checks.
- The full suite contains 239 tests (`python3.11 -B -m unittest discover -s tests`). Measured on one macOS machine, using a system temporary directory path without spaces: all passed in one full run each on Python 3.11 and 3.14. Strict plugin and marketplace validation passed on Claude Code 2.1.358. Linux and live Claude Code runtime compatibility were not tested.

## 0.1.2 — 2026-12-26

The guard, the reminders, the skill hints, the skills and the detection report work as in 0.1.1. This version
changes where the tests sit and what the manifest declares.

### Changed
- The test suite is no longer inside the plugin folder: `plugin/tests/` is now `tests/` at the repository root, next
  to `plugin/`. The plugin folder that Claude Code installs holds the hooks and their scripts, the detection report,
  the skills, its README and the icon. Run the tests from the repository root:
  `python3.11 -B -m unittest discover -s tests -v`. The tests find the plugin as the nearest folder above them that
  holds `plugin/.claude-plugin/plugin.json`.
- `plugin.json` declares `network.hosts` as an empty list: no part of the plugin connects to the network.
- A comment in `hooks/run_guard.sh` now says what `hooks/skills-list.txt` holds.

### Tests
- The manifest test checks that `network.hosts` is an empty list.

## 0.1.1 — 2026-12-25

Three safe commands that 0.1.0 refused now pass. The dangerous commands next to them are still refused by the same
rule; nothing else in the guard, the reminders, the skills or the detection report changed.

### Fixed
- An option inside a command substitution that forms the command name was counted as an option of the outer command:
  `gh pr view "$(gh pr list -R owner/repo --json number --jq '.[0].number')" --json files` was refused as
  `rm-recursive-unparsed-target`. Now such options belong to the substitution, but only when it is one simple command
  `gh pr list`, `gh pr view`, `gh issue list` or `gh issue view` whose options have data values (`--json` only
  `number` or `url`, `--jq` only with `--json` and only a path of field names and indexes); any other program keeps
  the decision of 0.1.0,
  so `$(y -R z)`, `"$(echo rm)" -rf /`, `$(echo rm -rf /)` and `x "$(rm -rf $X)"` are still refused.
- The patterns of `find` tests (`-name`, `-path`, `-fprintf` and the other tests of `find`) were read as a possible
  `rm` command name: `find . -path '*/x/*' -print0` and `find x -name '*' -print` were refused. Now they are
  patterns; the words after `-exec`, `-execdir`, `-ok` and `-okdir`, and what `xargs` runs, are still read as commands.
- A backtick inside Python code given through a quoted here-document was read as a command: a string holding
  `` `git reset --hard` `` in `python3 - <<'EOF'` was refused. Now it is text there. An unquoted here-document, a
  here-string, a pipe and the code of other languages are read as before, and a run call of Python (`os.system`) in
  the same here-document is still refused.
- *Known false stops* in the README: `find . -name rm -print` passes now; a `find` pattern that holds `rm` with
  options is still refused.

### Tests
- `FalseStopsInUse`: every closed false stop with its neighbouring forms that must stay refused, each with the rule
  0.1.0 gave it; catalog rows for the same forms. The decisions on the four regression sets (962, 2175, 1957 and 5110
  command inputs) are the same as in 0.1.0.

## 0.1.0 — 2026-12-23

First packaged version.

### Added
- License: Apache License 2.0 (`LICENSE`, `NOTICE`, `"license": "Apache-2.0"` in `plugin.json`); contribution rules
  with a Developer Certificate of Origin sign-off (`CONTRIBUTING.md`, `CONTRIBUTORS.md`), `CODE_OF_CONDUCT.md`, GitHub
  issue and pull request templates, `CODEOWNERS` and `FUNDING.yml`; install from GitHub (README, *Install*).
- Plugin manifest (`plugin/.claude-plugin/plugin.json`) and a one-plugin marketplace
  (`.claude-plugin/marketplace.json`) so the plugin installs with
  `claude plugin install guarded-auto-skills --marketplace ./guarded-auto-skills`.
- Hooks registered in `plugin/hooks/hooks.json`: a destructive-command guard on the Bash tool (`PreToolUse`),
  error-class reminders on prompts (`UserPromptSubmit`), a session note with the CTL-008 reminder (`SessionStart`) and
  the record of a sandbox refusal (`PostToolUse`, `PostToolUseFailure` on Bash). Checked offline in the event format
  of the Claude Code hooks reference.
- Launcher `plugin/hooks/run_guard.sh`: pins the newest `python3.N` (N ≥ 11) found on `PATH`, keeps all logs and
  state in `CLAUDE_PLUGIN_DATA` and always exits 0 (fail-open). With `GUARDED_AUTO_SKILLS_MODE=off` every call ends
  before Python starts and nothing is written. An explicit `GUARDED_AUTO_SKILLS_PYTHON` older than 3.11 is reported
  and an automatically chosen Python is used. The macOS `/usr/bin/python3` stub is not started when the command line
  developer tools are missing. No dependency on `dirname`.
- The launcher probes an interpreter before pinning it, replaces a pinned or explicit interpreter that stops working
  within the same call, and never fails silently: without a working Python every call shows a user-visible message
  and is recorded in `launcher_failures.jsonl`. Interpreters and hook runs are judged by their result, not their exit
  code: the probe and every hook run must return a one-time computed value, the hook's main() must be called and its
  answer must be the hook protocol; otherwise the call is recorded and a user-visible message is shown. The hook runs
  with `-I` through a loader that appends its own folder to the end of `sys.path`.
- A log or state file in the data directory that cannot be written (missing and not creatable, read-only, denied by a
  sandbox, a link) does not change the decision and is not silent: the call shows one message with the error code(s),
  and the shell's own error text is not printed. Covered: open/create, write (short writes included), writelines,
  flush, fsync and close of files and descriptors opened for writing in the data directory. A failed merge of the
  message into an answer that already has one is recorded as `emit_merge_failed`.
- No absolute path and no user name in the data directory: no bytecode cache (`python -B`), the interpreter pin is a
  name. The decision log keeps the input length and no hash of the input; the refusal record keeps HMAC-SHA256 values
  keyed with a random per-install key (`install_key`, mode 0600). The install key is written to a temporary file and
  linked into place, so two hooks started together read one key; it always lives in the data directory.
- Guard rules for `git reset --hard`, `git clean`, `git checkout` of paths, of a broad path or with `-f`,
  `git stash drop` / `clear`, `rm -rf` of a broad target, `find -delete` and `find -exec` deletes, inline interpreter
  code that deletes files (heredocs such as `python3 - <<'EOF' … EOF` included), `rm-recursive-git-dir`,
  `git-rm-force`, `git-mv-force`, `git-read-tree-reset`, `git-submodule-force`, `git-worktree-remove-force`,
  `git-tag-delete`, `git-ref-delete`, `git-reflog-expire`, `git-objects-prune`, `git-push-delete`,
  `interpreter-inline-delete`, `delegated-command-delete` and `command-too-complex`. System directories (`/etc`,
  `/usr`, `/var`, … — temporary roots excluded) are broad `rm -rf` targets; a recursive `rm` without `-f` is treated
  like one with `-f`; a quoted literal `rm` target is a path; `srm` is read like `rm`. Dry runs, a restore of staged
  files only (`-S`) and `git checkout --` without paths pass; `git checkout` of a path that exists in the working
  folder is refused. A commit message quoting a destructive command is data.
- What the guard reads:
  - a command inside `( … )`, `{ …; }`, the bodies of `if`, `while`, `until`, `for`, `case` and of a function, after
    `!`, inside `$( … )` and backticks, continued lines, comments, a redirection glued to a word
    (`git reset --hard>/dev/null`) and `rm -rf` targets after a `>|` / `2>|` redirection;
  - program names in any letter case and written as a wildcard (`/bin/r? -rf ~`, `g[i]t push --force`); a command
    name built by substitution or a variable; every later word of a command that names git, a shell, `eval`, `xargs`,
    `source` or `su`, checked as the start of a command;
  - git options in the shortened forms git accepts and in combined short flags, checked against git 2.54 itself (the
    accepted forms are in `tests/data/git_abbrev.json`); git aliases and `-c` settings that run commands,
    settings from `GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_n` / `GIT_CONFIG_VALUE_n` and `GIT_CONFIG_PARAMETERS`, and from
    a configuration file the command names through `HOME`, `XDG_CONFIG_HOME`, `GIT_CONFIG_*` or `include.path`; the
    settings listed under *Git settings that run a command*; prune periods shorter than 14 days;
  - code arguments (`trap`, `watch`, `env -S`, `su -c`, `parallel`, `xargs -I` / `-0`, editor and pager variables,
    `core.editor`), `--` after `-c` of a shell, a shell started by `xargs`, positional arguments of `sh -c`, zsh short
    forms with `{ }`, zsh `repeat` and `for i (…)`, `coproc`, `pwsh -c`, `nu -c`, `sqlite3 .system`, `vim -c '!…'`,
    `tmux new`, `lldb -o 'platform shell …'`, `script`, `flock`, `sandbox-exec`, `nix-shell --run`, `poetry` /
    `pipenv` / `pdm` / `rye` / `hatch` / `uv run`, and code reaching a shell, `source`, an interpreter, `awk -f
    /dev/stdin`, `osascript` or R through `< <( … )`, `/dev/stdin`, a here-string, a pipe or a redirect of any file
    descriptor (`bash 0<<< …`, `bash /dev/fd/3 3<<< …`, `exec {fd}<<< …`);
  - values written literally in the same command (`$'…'`, variables, `set --`, arrays, `IFS`, aliases, `echo` and
    `printf` output), a `cd` in the same command, a function defined in the command, a program linked or copied under
    another name in the command, a link made in the command and deleted through (`ln -s .. x && rm -rf x/`),
    `xargs git checkout --` and `parallel` with the paths filled in; a command is read up to its first NUL;
  - interpreter code in the languages and spellings listed under *Interpreter code the guard reads* (other spellings
    are not recognized): a delete call, a command string handed to a function that runs it, and a deleting command
    handed to git (settings, `rebase --exec`, `bisect run`, `filter-branch`, `difftool -x`, `grep -O`) or to a
    variable such as `PAGER`;
  - a wildcard that matches every entry of a protected folder on disk, any wildcard directly in the home folder, and a
    wildcard that reaches `.git` when names with a leading dot are matched.
- Past a reading limit (nesting, length, word count, unreadable shell) a command is refused as `command-too-complex`
  when it holds a word of any rule, a delete call of any language the guard reads included, and passes when outside
  data values it holds none (git subcommands that only read do not count; `rm` keeps
  `rm-recursive-glob-budget-exceeded`); a process substitution given as code whose body is not literal is refused as
  `command-too-complex`.
- Data is not read as a command: text values of options (`--body`, `-m`), here-strings into data programs,
  `$(cat <<'EOF' … EOF)` as an option value (`gh pr create --body`), request data of `curl` and `wget`
  (`-d 'cmd=rm -rf /'`), and text that only mentions a delete (`print('use os.remove(path)')`,
  `p File.method(:delete)`, `print(os.remove)`, `help(shutil.rmtree)`, `{rm: true}`).
- The repeat of a command that the sandbox refused before its payload (exit code 71, `sandbox_apply`) is refused. It
  is matched on the command, with continued lines joined and the ends trimmed, and on the session id, which both
  events must carry; the refusal record holds no hash of the working folder or the permission mode. A result with
  the `sandbox_apply` diagnostic and no exit code is read from its text, a command that reaches `sandbox-exec`
  through any form the guard reads (`bash -lc`, `bash -c --`, `$( … )`, deeper nesting) is recorded, and a Bash
  result without `sandbox_apply` starts no Python.
- A catalogue of what the guard covers (`tests/data/guard_catalog.json`): every git command and option the git
  2.54 manual describes as losing data without asking, and every sh, bash and zsh construct a command can arrive
  through, each with its rule or the reason it is not caught; the tests follow it.
- README: what is not caught is named under *What it does not catch*, the safe commands that are refused under *Known
  false stops*, and the detection report's two known limits (`rules: []`, U+2028 / U+0085 in a session id). The
  published list of what the guard stops and lets through holds 46 destructive commands, 32 safe look-alikes and 6
  forms that are not caught.
- Reminders come only on prompts about work (code, data, research: the words of `WORK_ANCHOR`): of 50 everyday
  prompts of the held-out reminder set, 6 get a reminder. Reminder and refusal texts are in English; prompts in
  English and Russian are recognised. `GUARDED_AUTO_SKILLS_DISABLED_CONTROLS` is read in any letter case.
- Skills folder with 43 skills, each in English and Russian. A second `SessionStart` hook adds the list of all skills
  to every session (`plugin/hooks/skills-list.txt` lists the skills' descriptions, one "Use when …" line per
  skill; a skill only the user can start is marked "manual only" with its command), with the instruction to
  check it before a task; no Python; off with `GUARDED_AUTO_SKILLS_SKILL_LIST=off`, which ignores spaces around its
  value.
  Skills included: 43
- Skill hints without a model: a second `UserPromptSubmit` hook (`plugin/hooks/hint/skill_hint.py`, started by
  `run_guard.sh hint`) names 0–3 shipped skills whose description and "When to use" text match the prompt
  (character 4-grams, BM25, "When not to use" veto, threshold 0.1389 calibrated on a tuning set of prompts not in the
  release). Each skill's "When to use" paragraph ends with a line of typical requests. Stores nothing about the
  prompt. It often misses the right skill (see README, *Skill hints*), so it is **off by default**: unless
  `GUARDED_AUTO_SKILLS_HINTS=on`, the launcher ends the hint call before starting Python.
- Detection report: `/guarded-auto-skills:detection-report` runs `plugin/report/guarded_auto_skills_report.py`
  through the launcher (`run_guard.sh report`, the same choice of Python 3.11 or newer as the hooks), a read-only
  report of probable errors over the plugin's own data directory; a source that cannot be read is `unknown` with a
  reason, never zero. The rule list of the report is read from the guard (`BLOCK_RULES`); a rule name the report does
  not know, a dropped row or a line that cannot be read makes the errors queue incomplete. Shipped code imports only
  the standard library and its own package.

### Tests
- Test suite (`tests/`), standard library only, Python 3.11+. Tests cover every launcher property; the plugin
  tree is compared before the first and after the last test. Tests never start the macOS system `python3` (3.9):
  stubs stand before it on every child's PATH and a test fails if one is called
  (`tests/_no_system_python.py`). The log-privacy test `tests/test_log_privacy.py` ships with the
  plugin.
- Four regression sets of command inputs with their expected decisions, under `tests/data/`: 962 inputs
  (`review_cases_a.json`), 2175 (`review_cases_b.json`), 1957 (`review_cases_c.json`) and 5110
  (`review_cases_d.json`); held-out prompts for reminders and hints (`heldout_reminders_and_hints.json`); 40 everyday
  held-out prompts for skill hints (`hints_everyday_heldout.json`; 12 of 40 get a hint).

### Known gaps
- No checks on file edits or on `Stop` in this version.
