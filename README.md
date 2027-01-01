# guarded-auto-skills — a Claude Code plugin

guarded-auto-skills does the following in every Claude Code session where it is enabled:

1. **Stops destructive shell commands before they run.** Before a Bash command runs in Claude Code, the guard reads it
   and refuses commands that destroy uncommitted or unrecoverable work: `git reset --hard`, `git clean -f`, `git checkout`
   of paths, `git stash drop`, `git push --force`, `rm -rf` of a broad target, `find … -delete`, inline interpreter
   code that deletes files, and a few more. The full list with examples is in *What the guard blocks*. Program
   names are read in any letter case, and every later word of a command is checked as the start of a command, so
   wrappers (`eval`, `bash -c`, `sudo`, `env -S`, `xargs`, `trap`, `watch`, `nice` and others) are looked through.
   A command that the macOS sandbox refused before it started (exit code 71) is not repeated unchanged.
2. **Adds short reminders to prompts.** When a prompt is about one of eight kinds of work (changing code, plans,
   sources, math, automation, error history, a review that goes in circles, repeating a failed command), a short
   checklist is added to the session's context. It never blocks a prompt. English and Russian prompts are recognised.
   At the start of a session a short note with the reminder about repeating a failed action is added. See
   *Reminders against mistakes*.
3. **Ships 43 skills and lists them at the start of every session.** Each skill is a written procedure for one kind
   of task. At every session start the plugin adds the list of all 43 skills to the session's context, one line each
   with the skill's own "Use when …" sentence, and asks Claude to check the list before a task and open the skill that
   fits. See *Skills*.

   Skills included: 43

4. **Can suggest skills for a prompt — off by default.** A second prompt hook can name up to three skills that match
   the prompt. It often misses, so it stays off unless you set `GUARDED_AUTO_SKILLS_HINTS=on` (see *Skill hints*).

No network access and no model calls: the hooks are local Python scripts using only the standard library, and the
skill list is a text file printed by the launcher.
One skill runs a model itself: `skill-visibility-check` (its `check.py` and `batch.py`) starts `claude -p`
sessions when you run it; nothing else in the plugin does.

## What makes it different

Each point below quotes the result of a test run on this release or a count from a file that ships with it.

- **A published list of what it stops and what it lets through.** 46 destructive commands, 32 safe look-alikes and 6
  known uncaught forms ship with the tests and are fed to the installed hook the way Claude Code does, together with a
  catalogue of git commands and shell constructs (`tests/data/guard_catalog.json`). Result:
  “dangerous denied 46/46, safe silent 32/32, not-caught forms silent 6/6”.
- **`rm -rf` with a wildcard is checked against the disk.** The wildcard is expanded where the command would run, and
  the command is refused when it would empty your home folder, the working folder, one of its parents or the root —
  also when the path is written in a different letter case. Count from `tests/data/review_cases_a.json`: 22
  commands start with `rm -r`, hold a `*` and have the expected decision `"exp": "deny"`; all 22 are refused, and in 3
  of them the path is written in a different letter case (`PROJ` for `proj`).
- **Commands expected to pass are let through.** The regression sets that ship with the tests
  (`tests/data/review_cases_a.json` to `review_cases_d.json`) hold 1526 cases whose expected decision is
  `"exp": "allow"`. Count from those files: 1523 are let through; the other 3 are refused, and
  `tests/test_plugin.py` names each with its reason.
- **A broken guard says so.** If no working Python is found, the hook file is damaged or the interpreter is killed,
  every call shows *guarded-auto-skills is NOT protecting this session*. Result: “'NOT protecting' shown True”.
- **Logs keep no command or prompt text.** Logs store the length of each input, not the input and not a plain hash of
  it (a refusal record keeps keyed hashes, see *What it writes*). A marker put
  into commands and prompts, and the absolute paths of the run, were searched for in every log file. Result: “hits of
  marker / absolute paths: none”.

## Чем отличается

Каждый пункт ниже цитирует результат проверочного прогона этого выпуска или счёт по файлу, который поставляется с ним.

- **Опубликованный список: что останавливается и что пропускается.** 46 разрушительных команд, 32 безопасные похожие и
  6 известных непойманных форм поставляются с тестами вместе с каталогом команд git и конструкций оболочки
  (`tests/data/guard_catalog.json`) и подаются установленному хуку так же, как это делает Claude Code.
  Результат: “dangerous denied 46/46, safe silent 32/32, not-caught forms silent 6/6”.
- **`rm -rf` с шаблоном проверяется по диску.** Шаблон раскрывается там, где выполнилась бы команда, и команда
  отклоняется, если опустошила бы домашнюю папку, рабочую, её родителя или корень — в том числе когда путь написан в
  другом регистре. Счёт по `tests/data/review_cases_a.json`: 22 команды начинаются с `rm -r`, содержат `*` и
  имеют ожидаемое решение `"exp": "deny"`; все 22 отклоняются, в 3 из них путь написан другим регистром (`PROJ`
  вместо `proj`).
- **Команды, которые должны проходить, проходят.** Наборы регрессий, которые поставляются с тестами
  (`tests/data/review_cases_a.json` – `review_cases_d.json`), содержат 1526 случаев с ожидаемым решением
  `"exp": "allow"`. Счёт по этим файлам: 1523 пропускаются; остальные 3 отклоняются, и `tests/test_plugin.py`
  называет каждый с причиной.
- **Сломанная защита сообщает об этом.** Если рабочего Python нет, файл хука повреждён или интерпретатор убит, каждый
  вызов показывает *guarded-auto-skills is NOT protecting this session*. Результат: “'NOT protecting' shown True”.
- **В журналах нет текста команд и запросов.** Журналы хранят длину ввода, а не сам ввод и не простой хэш от него
  (запись об отказе хранит хэши с ключом, см. *What it writes*). Метку, вставленную в
  команды и запросы, и абсолютные пути прогона искали во всех файлах журналов. Результат: “hits of marker / absolute
  paths: none”.

## Requirements

- Claude Code **2.1.295 or newer**, with plugin support; a current release is recommended.
  This floor comes from the [hook reference](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails):
  the Bash PreToolUse hook sets `"onFailure": "block"`, which Claude Code supports from 2.1.295. With it, a launcher
  that cannot be started (for example, without a plugin root) refuses the Bash command; in older versions, by the
  same reference, such a failure is a non-blocking error and the command runs. If you used an earlier version of
  this plugin with Claude Code older than 2.1.295, update Claude Code before installing 0.1.4. The floor is taken
  from the documentation; the only version this plugin was run on is Claude Code 2.1.358 (one machine), and it is
  not a claim that every version from 2.1.295 has been tried. The
  [manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference#where-each-variable-resolves)
  specifies shell-form hooks and the plugin-root placeholder. Each registration is one fixed shell command,
  `/bin/sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh"` with an optional mode word; it does not use the exec-form
  `args` field. JSON arrives on stdin as data to the launcher. Measured with Claude Code 2.1.358: a plugin root
  holding spaces, quotes, `$`, backticks and backslashes reached the launcher as one unchanged path, and with the
  launcher missing the Bash command was refused.
  Нужен Claude Code 2.1.295 или новее: с этой версии, по справочнику хуков, работает `"onFailure": "block"`, и
  сбой запуска защиты отказывает команде; в более старых версиях команда при таком сбое выполняется. Если вы
  пользовались прежней версией плагина с Claude Code старше 2.1.295, обновите Claude Code до установки 0.1.4.
  Нижняя граница взята из документации; проверен плагин только на Claude Code 2.1.358 (один компьютер).
- macOS or Linux, `sh`, and Python 3.11 or newer on `PATH`. Windows is not supported. The `python3` that comes with
  macOS is too old: install a current Python, for example from python.org or with your package manager.

Without a working Python 3.11+ the guard cannot run. It does not fail silently: every Bash call and every
prompt then shows the message *"guarded-auto-skills is NOT protecting this session: …"* with what is wrong and
how to fix it, and a line is added to `launcher_failures.jsonl` (see *What it writes*). Claude Code
itself keeps working; commands are not blocked while the guard is down.

If the running guard encounters an internal error while deciding on a Bash command, enforce mode
blocks that command rather than treating incomplete analysis as permission. Shadow mode reports the
error without blocking; off mode remains off. This does not change the launcher warning and availability
behavior described above when the interpreter cannot start.

## Install

From GitHub, inside a Claude Code session:

```
/plugin marketplace add knbtz65v2c-pixel/guarded-auto-skills
/plugin install guarded-auto-skills@guarded-auto-skills
```

From a clone or an unpacked copy of this repository (the folder that contains `.claude-plugin/`):

```bash
claude plugin install guarded-auto-skills --marketplace ./guarded-auto-skills
```

The path must start with `./` or `../`. The command adds the marketplace and installs the plugin
for your user (`--scope project` installs it for the current project only). Start a new Claude Code
session afterwards; hooks are loaded when a session starts.

To try it for one session without installing:

```bash
claude --plugin-dir ./guarded-auto-skills/plugin
```

## What the guard blocks

Before a Bash command runs, the guard reads the command text. If it matches one of the rules below, the command is
refused and Claude Code receives `[Guarded Auto Skills] blocked by rule <rule>`. Every example in the table was run through
the installed hook with Python 3.14 and Python 3.11: the command in the third column was refused with that rule, the
command in the fourth column was let through.

| Rule | What it stops | Example it stops | Similar command it lets through |
|---|---|---|---|
| `rm-recursive-broad-target` | `rm -r` (with or without `-f`) of the root, your home folder, the working folder, one of its parents or a system folder, also through a wildcard or a list that matches every entry of such a folder on this disk (`rm -rf [a-z]*` in the working folder), and any wildcard directly in your home folder (`rm -rf ~/D*`), whatever it matches | `rm -r ~` | `rm -rf ./build` |
| `rm-recursive-git-dir` | `rm -r` of `.git` or of a path inside it, also through a wildcard that reaches it when the shell matches names starting with a dot (`rm -rf ?git`) | `rm -rf .git` | `rm -rf .github` |
| `rm-recursive-unparsed-target` | `rm -r` whose target cannot be read safely: a variable, a command substitution, unusual characters | `rm -rf $HOME/*` | `rm -f "$HOME/notes.txt"` |
| `rm-recursive-glob-cwd-unknown` | `rm -r` with a relative wildcard after `cd` or another command in the same line, where the folder is not known | `cd build && rm -rf *.o` | `rm -rf build/*.o` |
| `rm-recursive-glob-unbounded` | `rm -r` with a wildcard in a folder name followed by more levels (`*/x`), when that folder is your home folder itself or lies outside the working folder, the subfolders of your home folder and the temporary folders `/tmp`, `/var/tmp`, `/var/folders` (also under `/private`) | `rm -rf /*/*/*/zz-nonexistent*` | `rm -rf build/*/*.o` |
| `rm-recursive-glob-too-wide` | `rm -r` with a wildcard that matches more than 10 000 entries | `rm -rf ./wide/*` (10 001 files) | `rm -rf ./small/*` (3 files) |
| `rm-recursive-glob-budget-exceeded` | a command with `rm` that is too long (over 100 000 characters) or too slow (over 2 seconds) to check | `echo <100 001 characters> && rm -rf build` | the same without `rm` |
| `find-delete` | `find … -delete` | `find . -name '*.tmp' -delete` | `find . -name '*.tmp' -print` |
| `find-exec-delete` | `find … -exec rm` (also `rmdir`, `unlink`, `shred`, `git rm -f`, `-execdir`, `-ok`, `-exec sh -c 'rm …'`), `fd -x rm`, a list of files from `find`, `gfind`, `fd`, `fdfind`, `ls`, `gls`, `lsd`, `exa`, `eza`, `tree`, `locate`, `mdfind`, `rg --files`, `git ls-files` / `ls-tree` / `ls-remote` / `diff` / `diff-files` / `diff-index` / `status` / `grep` (also with `-z` / `-print0`) piped into `xargs` that runs `rm`, `rmdir`, `unlink`, `shred` or `srm` | `find . -type f -exec rm {} +` | `find . -type f -exec grep -l x {} +` |
| `interpreter-inline-delete` | inline code of Python, Node, Deno, Bun, Perl, Ruby (also `irb`), PHP, Lua, R, Tcl (`tclsh`, `wish`, `expect`), Julia, Swift, awk, AppleScript or PowerShell that calls a delete, hands a command that deletes to a run call or runs a destructive command, in the spellings listed under *Interpreter code the guard reads* (a command in backticks, `qx(…)`, `%x(…)` or before awk `| getline` is read only as a command line); also fed as a heredoc, a here-string, through a pipe, `< <( … )` or `/dev/stdin` | `python3 -c "import shutil; shutil.rmtree('build')"` | `python3 -c "import shutil; print(shutil.rmtree.__doc__)"` |
| `delegated-command-delete` | a command handed to another program to run later that deletes files: a git setting from the list under *Git settings that run a command* (also given through `GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_n` / `GIT_CONFIG_VALUE_n` or `GIT_CONFIG_PARAMETERS`), a git option (`rebase --exec`, `bisect run`, `filter-branch` filters, `difftool -x`, `grep -O`, `submodule foreach`), or one of the variables `GIT_EDITOR`, `EDITOR`, `VISUAL`, `GIT_SEQUENCE_EDITOR`, `GIT_PAGER`, `PAGER`, `MANPAGER`, `LESSOPEN`, `GIT_SSH_COMMAND`, `GIT_SSH`, `GIT_ASKPASS`, `SSH_ASKPASS`, `GIT_EXTERNAL_DIFF`, `GIT_PROXY_COMMAND`, `BROWSER`, `PROMPT_COMMAND`, `BASH_ENV`, `ENV` | `git -c core.pager='rm -rf build' log` | `git -c core.pager='less -R' log` |
| `command-too-complex` | a command the guard cannot read to the end (nested more than four levels deep through `bash -c`, `eval`, `$( … )` or heredocs, longer than 100 000 characters, more than 20 000 words, or not readable as shell) that contains a word of any rule (`git`, `rm`, `rmdir`, `unlink`, `shred`, `xargs`, `find … -delete` or `-exec`, a delete call of an interpreter), also once quoting is taken away (`g''it`), or that runs code the guard did not read (a shell, PowerShell, an interpreter, awk, `osascript`, `eval`, `source`, a command substitution used as a command); `rm -r` keeps its own rules | `echo $(echo $(echo $(echo $(echo $(git reset --hard)))))` | `echo $(echo $(echo $(echo $(echo $(date)))))` |
| `git-reset-hard` | `git reset --hard` | `git reset --hard` | `git reset --soft HEAD~1` |
| `git-checkout-discard` | `git checkout` that throws away changes (`--` followed by a path, `-f` / `--force`, `-p` / `--patch`, `--pathspec-from-file`; without `-b`, `-B` or `--orphan`: a path that exists in the working folder (not inside nested code), or a broad path — `.`, `./`, `:`, `:/`, `*`, a path starting with `./`, `../`, `:/` or `:(`, or any word with `*`, `?` or `[`), `git switch -f` / `--discard-changes`, `git checkout-index -f` | `git switch --discard-changes main` | `git checkout -b feature` |
| `git-restore-worktree` | `git restore` of working files | `git restore .` | `git restore -S file.txt` |
| `git-clean-force` | `git clean` with `-f`, unless it is a dry run (`-n`, `--dry-run`); any `git clean` with `clean.requireForce` false; setting `clean.requireForce` to false | `git clean -fd` | `git clean -fn` |
| `git-rm-force` | `git rm -f`, unless it is a dry run | `git rm -f a.txt` | `git rm a.txt` |
| `git-mv-force` | `git mv -f` onto a file that exists (not inside nested code, not with a here-string) | `git mv -f a.txt b.txt` | `git mv a.txt c.txt` |
| `git-read-tree-reset` | `git read-tree --reset` | `git read-tree --reset -u HEAD` | `git read-tree HEAD` |
| `git-submodule-force` | `git submodule deinit -f`, `git submodule update -f` | `git submodule update --force` | `git submodule update --init` |
| `git-worktree-remove-force` | `git worktree remove -f` | `git worktree remove --force ../w` | `git worktree remove ../w` |
| `git-stash-drop` | `git stash drop` and `git stash clear` | `git stash drop` | `git stash list` |
| `git-branch-force-delete` | `git branch -D`, `-M`, `-C`, or delete together with force (`-df`, `-d -f`, `--delete --force`) | `git branch -D old-feature` | `git branch -d old-feature` |
| `git-tag-delete` | `git tag -d`, `git tag -f` (tags have no reflog) | `git tag -d v1` | `git tag v1` |
| `git-ref-delete` | `git update-ref -d` or `--stdin`, `git symbolic-ref -d` | `git update-ref -d refs/heads/b` | `git update-ref refs/heads/b HEAD` |
| `git-reflog-expire` | `git reflog expire` with an expiry other than `never`, `git reflog delete`, `git reflog drop`, `git refs migrate --no-reflog` | `git reflog expire --expire=now --all` | `git reflog expire --all` |
| `git-objects-prune` | `git gc --prune=<time>` other than `never`, `git prune`, `git repack -a -d` without `-A`, `-k` or `--cruft`, `gc.pruneExpire` or `gc.reflogExpire` set to `now` | `git gc --prune=now` | `git gc` |
| `git-force-push` | `git push --force`, `-f` (also as `-uf`), `--force-with-lease`, `--force-if-includes`, a `+branch` refspec, `git send-pack --force` | `git push origin +main` | `git push origin main` |
| `git-push-delete` | `git push --delete`, `-d`, a `:branch` refspec, `--mirror`, `--prune` | `git push origin :old` | `git push origin main` |
| `git-alias-unparsed` | a git alias (given with `-c`, set earlier in the command or read from a git config file) whose text cannot be split into words, or aliases nested deeper than the guard reads | `git -c alias.x="log 'oops" x` | `git -c alias.x="log --oneline" x` |

**Also stopped, though it can be safe:** any `rm` whose target is an unquoted variable, even without `-r`
(`rm -f $HOME/notes.txt`, `rm -f $TMPDIR/x.log`), because the variable could carry flags. Put the variable in quotes
and a delete without `-r` passes (`rm -f "$HOME/notes.txt"`). With `-r` a target that holds a variable is
stopped even in quotes (`rm -rf "$TMPDIR/x"`), because the guard cannot see where it points: write the full path.

**Where the guard reads a command.** In a line of several commands (`;`, `&&`, `||`, `|`, `|&`, `&`, a new line,
a line continued with a backslash), inside `( … )`, `{ …; }`, `$( … )`, backticks and process substitution
(`<( … )`, `>( … )`, zsh `=( … )`), in the bodies of `if`, `while`, `until`, `for`, `select`, `case`, of a function
and of `coproc`, in zsh `repeat N …` and `for i (…) …`, and after `!`. Inside nested code (`bash -c`, `sh -c`,
`zsh -c`, `eval`, `$( … )`, backticks, process substitution, the run calls of interpreter code) the checks that need
the working folder are not made: `git checkout` of a path that exists there and `git mv -f` onto an existing file. The wrappers `sudo`, `doas`, `env`, `command`, `builtin`, `exec`, `nohup`, `time`, `nice`, `timeout`, `stdbuf`, `caffeinate`,
`chronic`, `unbuffer`, `taskpolicy`, `arch`, `xcrun`, `noglob`, `nocorrect`, `xargs`, zsh `-` are skipped with their options,
and so are the launchers `poetry run`, `pipenv run`, `pdm run`, `rye run`, `hatch run`, `uv run`, `script`, `flock`, `sandbox-exec`, zsh
`repeat N` and `coproc`. In any command, every later word that names git, a shell, an interpreter of the `interpreter-inline-delete` row, `find`, `fd`, `eval`, `xargs`, `source`, `.`,
`su`, `runuser`, `trap`, `watch`, `parallel` or `osascript` is read as the start of a command, except in the commands whose words are data:
`echo`, `printf`, `[`, `[[`, `alias`, `apropos`, `compgen`, `complete`, `declare`, `export`, `getopts`, `hash`,
`help`, `history`, `info`, `local`, `man`, `printenv`, `read`, `readonly`, `test`, `tldr`, `type`, `typeset`,
`unalias`, `unset`, `whatis`, `whereis`, `which` (an assignment or a value of `export`, `declare`, `local`,
`readonly`, `typeset` that holds `rm -r` of a protected target is still refused, see *Known false stops*). Code
arguments are read too: `trap '…' EXIT`, `watch '…'`,
`-c '…'` and `--command` of `su`, `runuser`, `sg`, `login`, `nsenter`, `chroot`, `script`, and of `flock` before
the lock file,
`nix-shell --run '…'`, `nix … --command '…'`, `env -S '…'`, and variables or git
settings that name a command (`GIT_EDITOR=…`, `PAGER=…`, `core.editor=…`). Program names are compared in any letter
case (`GIT`, `Rm`), as macOS file names are. A `#` that starts a word begins a comment, which is not read. Code given
to a shell, an interpreter, `source` or `xargs` (also with `-I{}` and `-0`) through a heredoc, a here-string (`<<<`)
of any file descriptor (`bash 0<<< …`, `bash /dev/fd/3 3<<< …`, `exec {fd}<<< …; bash <&$fd`), a pipe from `echo`
or `printf`, or `<( echo … )` is read like a command. A heredoc given to any other program that does not only read
data (`cat`, `tee`, `grep`, `rg`, `head`, `tail`, `less`, `more`, `wc`, `sort`, `uniq`, `cut`, `tr`, `git`, `diff`,
`cmp`, `od`, `xxd`, `hexdump`, `base64`, `md5`, `md5sum`, `shasum`, `sha1sum`, `sha256sum`, `jq`, `yq`, `column`,
`fold`, `fmt`, `nl`, `tac`, `rev`, `printf`, `echo`, `paste`, `comm`, `join`, `strings`, `file`, `gzip`, `bzip2`,
`xz`, `zstd`, `pbcopy`, `xclip`, `mail`, `true`, `:`) is read as commands too, so a makefile given to `make -f -` through a
heredoc is read; a here-string or a pipe into such a program is not. Values written literally in the same
command are filled in before the check: `$'…'` strings, variables assigned there (`X=--hard; git reset $X`,
`${X:---hard}`, `cmd='…'; $cmd`), `set -- …` with `"$@"`, arrays, `IFS=…`, aliases defined there, and the output of
`echo` and `printf` in `$( … )` or backticks, also `$(cat <<'EOF' … EOF)`. A function defined in the same command
(`g() { git "$@"; }; g reset --hard`) is read with its arguments, and a program linked or copied under another name in
the same command (`ln -s "$(command -v git)" g; ./g …`) is read as that program. A `cd` earlier in the same command is followed: what comes after it is
checked in the new folder as well, and the folder the command started in stays protected. Git is read through `-c` options, aliases (given with `-c`, set with `git config alias.…` earlier
in the same line, or already in your git configuration, which the guard asks with `git config --get` and a one-second
limit), the settings of a git configuration file that `HOME`, `XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL`,
`GIT_CONFIG_SYSTEM`, `GIT_CONFIG`, `-c include.path` or `-c includeIf.….path` name with a literal value in the
command (read when the command writes that file with `printf`, `echo`, `cat` or `tee`, or when it already exists and
is at most 64 KB), configuration that runs a command (the keys under *Git settings that run a command*), commands that
run shell code (`submodule foreach`, `rebase -x`, `bisect run`, `filter-branch`) and the `git-<command>` form. Long git
options are read in every shortened form git 2.54 accepts (`--ha` for `--hard`); which forms git accepts was measured
on git 2.54 itself (the accepted forms are in `tests/data/git_abbrev.json`), and a form git refuses as ambiguous
(`git push --forc`) does not run. Combined short flags (`-qf`, `-xfd`) are read too. Every git command and option the
git manual describes as losing data without asking, and every shell construct a command can arrive through, is listed
with its rule or the reason it is not caught in `tests/data/guard_catalog.json`; the tests follow that list.

Positional arguments given after `sh -c '…'` are filled in (`$0`, `$1`, `"$@"`), and zsh short forms of `if`,
`while`, `for` and `repeat` with `{ … }` are read. Programs that run a command string of their own are read too:
`pwsh -c`, `nu -c`, `sqlite3 '.system …'`, `vim -c '!…'`, `tmux new '…'`, `lldb -o 'platform shell …'`. Git settings
given through the environment (`GIT_CONFIG_COUNT` with `GIT_CONFIG_KEY_n` and `GIT_CONFIG_VALUE_n`,
`GIT_CONFIG_PARAMETERS`) are read like `-c`. A command is read up to its first NUL character. The value of an option
that carries text (`-m`, `--message`, `--msg`, `--body`, `--title`, `--description`, `--notes`, `--note`, `--comment`,
`--subject`, `--summary`, `--text`; for git also `--grep`, `--format`, `--pretty`, `--author`, `--committer`, `--date`,
`--trailer`; for `curl` `-d`, `--data`, `--data-ascii`, `--data-binary`, `--data-raw`, `--data-urlencode`, `--json`, `-F`,
`--form`, `--form-string`, `-H`, `--header`, `-A`, `--user-agent`, `-e`, `--referer`, `-b`, `--cookie`, `-u`, `--user`,
`--url-query`; for `wget` `--post-data`, `--body-data`, `--header`, `-U` with a separate value, `--user-agent`, `--referer`) and a here-string into a program that only
reads data (`tee`, `cat`, `grep`) are data, not a command, and so is `$(cat <<'EOF' … EOF)` given as such a value
(`gh pr create --body "$(cat <<'EOF' … EOF)"`). A command the guard cannot read to the end (nesting, length, word
count, an unreadable shell construct, two seconds of reading) is refused when, outside such data values and outside
heredocs into data programs, it contains a word of any rule: `rm` (refused as `rm-recursive-glob-budget-exceeded`),
`rmdir`, `unlink`, `shred`, `srm`, `xargs`, `find -delete` / `-exec` / `-ok`, git with any subcommand other than one
that only reads (`rev-parse`, `status`, `log`, `show`, `describe`, `ls-files`, `ls-tree`, `cat-file`, `show-ref`,
`for-each-ref`, `merge-base`, `name-rev`, `blame`, `shortlog`, `version`, `--version`, `diff`, `grep`,
`remote -v` / `show` / `get-url`), or a delete call of the table under *Interpreter code the guard
reads*; the refusal is `command-too-complex`. It is refused the same way when such a word appears once quotes,
backslashes, `$'…'` escapes and `$` expansions are taken away (`g''it reset --hard`), or when it runs code the
guard did not read: a shell, PowerShell, an interpreter, awk, `osascript`, `eval` or `source` as a program (also
after `uv run` and similar launchers), or a command substitution used as a command. This shorter check is a
word-based heuristic, not the full reading. The tests check that it refuses every command the four regression
sets record as refused (8 495 commands) and padded forms of the classes above; other spellings are not covered by
that check. A long command of data alone passes.

**Interpreter code the guard reads.** The `interpreter-inline-delete` rule reads the programs, the ways of giving code
and the spellings listed here. Other spellings inside interpreter code are not recognized.

| Program (any letter case, also with a path) | Code is read from |
|---|---|
| `python`, `python3`, `python3.N`, `pypy`, `pypy3`, `ipython` | `-c CODE`, also at the end of a group of short options (`-Ic`); `-W`, `-X`, `-Q` take a value; `-m` ends the reading |
| `node`, `nodejs`, `bun`, `deno` | `-e`, `-p`, `-pe`, `--eval`, `--print` (also `=CODE`), `deno eval`; for `node`, `nodejs` and `bun` the next word is the value of `-r`, `--require`, `--import`, `--loader`, `--experimental-loader`, `--input-type`, `--stack-size`, `--conditions`, `-C`, `--title`, `--env-file`, `--max-old-space-size`, `--disable-warning`, `--redirect-warnings`, `--unhandled-rejections`, `--dns-result-order` |
| `perl`, `ruby` | `-e`, Perl also `-E`; several `-e` are read as one program |
| `php` | `-r`, `--run`, `-B`, `--process-begin`, `-R`, `--process-code`, `-E`, `--process-end` |
| `lua`, `luajit` | `-e`; `-l` (LuaJIT also `-j`) takes a value |
| `Rscript`, `R`, `swift` | `-e` |
| `julia` | `-e`, `-E`, also `-qE` |
| `expect` | `-c` |
| `awk`, `gawk`, `mawk`, `nawk` | the program text, `-e`, `--source` |
| `osascript` | every `-e`, AppleScript or, with `-l JavaScript`, JavaScript |
| `pwsh`, `pwsh-preview`, `powershell` | `-c`, `-Command` and its shortenings from `-com`, `--command`, `-CommandWithArgs`, `-cwa`, standard input with `-Command -`, `-File -` or no file |
| `irb`, `tclsh`, `wish` | only the inputs of the next paragraph |

Code of every program in this table is also read when it comes through a heredoc, a here-string (`<<<`) of any file
descriptor, a pipe from `echo` or `printf`, `< <( echo … )`, `-` or `/dev/stdin`.

| Language | Delete calls read |
|---|---|
| Python | `shutil.rmtree`, `os.remove`, `os.unlink`, `os.rmdir`, `os.removedirs`, any `.unlink(…)` or `.rmdir(…)` (`Path('x').unlink()`), and these names imported bare from `os`, `shutil`, `pathlib` or `os.path` (`from os import remove as r`, also in parentheses over several lines) |
| Node, Bun, Deno | `fs.rm`, `fs.rmdir`, `fs.unlink`, also through `fs.promises`; any `.rm(…)`, `.rmSync(…)`, `.rmdirSync(…)`, `.unlinkSync(…)`; the names `rm`, `rmSync`, `rmdir`, `rmdirSync`, `unlink`, `unlinkSync` taken from `fs`, `node:fs` or `fs/promises` with `require` or `import` (also under a new name); `rimraf`, `rimraf.sync`, `Deno.remove`, `Deno.removeSync` |
| Perl | `unlink`, `rmdir`, `remove_tree`, `rmtree`; `unlink` and `rmdir` also without parentheses before `for`, `foreach`, `glob`, `map`, `grep`, `sort`, `keys`, `values`, `readdir` or at the end of a statement |
| Ruby | `File.delete`, `File.unlink`, `Dir.delete`, `Dir.unlink`, `Dir.rmdir`, `FileUtils.rm`, `rm_f`, `rm_r`, `rm_rf`, `rmdir`, `rmtree`, `remove_dir`, `remove_entry`, `remove_entry_secure`, `remove_file`, `safe_unlink`, with or without parentheses; these names bare after `include FileUtils`; `.rmtree`, `.unlink`, `.rmdir` without parentheses; `Pathname(…)` or `Pathname.new(…)` with `.delete`, `.unlink`, `.rmtree`, `.rmdir`; `&File.method(:delete)` and `File.method(:delete).call` (also for `Dir`, `FileUtils`, `Pathname` and the names above except `safe_unlink`) |
| PHP | `unlink`, `rmdir`; `'unlink'` or `'rmdir'` as the first argument of `array_map`, `call_user_func`, `call_user_func_array` or `register_shutdown_function`, or stored in a variable (`$f = 'unlink'`) |
| Lua | `os.remove` |
| R | `unlink`, `file.remove` |
| Julia | `rm` |
| Tcl | `file delete` |
| Swift, JavaScript for Automation | `.removeItem(…)`, `.removeItemAtPath`, `.removeItemAtURL`, `.removeItemAtPathError`, `.removeItemAtURLError` |
| PowerShell | the commands `Remove-Item`, `ri`, `del`, `erase`, `rd`, `rmdir`, `rm`; `[IO.File]::Delete(…)`, `[IO.Directory]::Delete(…)` (also with `System.`); `.Delete(…)` on any object |

In every language a delete call above is read when it is called; when it is stored under another name and that name
is called (`x = os.remove; x(…)`, `local r = os.remove`); when it is passed by name to `map`, `starmap`, `imap`,
`imap_unordered`, `map_async`, `filter`, `forEach`, `each`, `apply`, `apply_async`, `submit`, `then` or `for_each`;
when it is written as `getattr(obj, 'name')`, `obj.__dict__['name']`, `vars(obj)['name']` or `obj['name']` with the
name as one literal; in parentheses (`(os.remove)(…)`); through `.call(…)` or `.apply(…)` (JavaScript) or
`.send(:name, …)`, `.public_send`, `.__send__` (Ruby); with Ruby's `::` in place of `.`; through a module renamed with
`import os as o` or `o = os` (also `shutil`, `subprocess`, `pathlib`, `fs`, `child_process`, `FileUtils`, `File`,
`Dir`), `__import__('os')` or `const f = require('fs')`; and across a line continued with a backslash. Perl `q(…)`
and `qq(…)` strings are read as strings.

A command run from that code is read like a command line when it is a literal string, or a list or tuple of literal
strings, given to: `system`, `popen`, `Popen`, `run`, `call`, `check_call`, `check_output`, `getoutput`,
`getstatusoutput`, `exec`, `execSync`, `execFile`, `execFileSync`, `spawn`, `spawnSync`, `shell_exec`, `passthru`,
`proc_open`, `pcntl_exec`, `doShellScript`, `execute` (`os.execute`), `system2`, `capture2`, `capture2e`, `capture3`,
`popen2`, `popen3` (`io.popen`), `pipeline`, the `execl…` / `execv…` and `spawnl…` / `spawnv…` families,
`posix_spawn`, `posix_spawnp`; Ruby and Perl `system`, `exec` and `spawn` without parentheses; Perl `open` of a
pipe to `sh`, `bash`, `zsh`, `dash` or `ksh`; awk `print … | "sh"`;
AppleScript `do shell script "…"`; Tcl `exec` and `spawn`; `Deno.Command('…', {args: […]})`; in PowerShell any
command written in the code, `Invoke-Expression` / `iex` with a literal string, read as a command line (the PowerShell delete commands of the
table inside it are not read), and `Start-Process` with
`-ArgumentList`. A literal string in the code is read as code only when the code also evaluates code (`exec`,
`eval`, `compile`, `execfile`, `runpy`, `Function`, `instance_eval`, `class_eval`, `module_eval`, `load`,
`loadstring`, `dostring`, `include_string`, `evalfile`, `run_path`, `run_module`, `interp`) or uses one of the run
calls above; otherwise text such as `print('use os.remove(path) to delete a file')` is data. A command in backticks,
`qx(…)` or `%x(…)` (Perl, Ruby) or before awk `| getline` is read only as a command line, by the rules of the table
above: `ruby -e '`rm -rf ~`'` is refused, `ruby -e '`rm -rf build`'` passes like `rm -rf build` itself, while
`ruby -e 'system("rm -rf build")'` is refused as `interpreter-inline-delete`.

**Git settings that run a command.** These keys are read as a command when they are given with `-c`, `git config`,
the environment (`GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS`) or a git configuration file the command names:
`alias.*`, `core.pager`, `core.editor`, `core.sshCommand`, `core.askPass`, `core.fsmonitor`, `core.hooksPath`,
`core.gitProxy`, `core.alternateRefsCommand`, `sequence.editor`, `pager.*`, `diff.external`, `diff.*.textconv`,
`diff.*.command`, `merge.*.driver`, `filter.*.clean`, `filter.*.smudge`, `filter.*.process`, `credential.helper`,
`credential.*.helper`, `gpg.program`, `gpg.*.program`, `difftool.*.cmd`, `mergetool.*.cmd`,
`uploadpack.packObjectsHook`, `remote.*.uploadpack`, `remote.*.receivepack`, `sendemail.sendmailCmd`,
`sendemail.toCmd`, `sendemail.ccCmd`, `sendemail.headerCmd`, `interactive.diffFilter`, `man.*.cmd`, `browser.*.cmd`, and `submodule.*.update` with a value starting with `!`. An alias that does not start with `!` is read as a
git command, also when it names another alias. `gc.pruneExpire`, `gc.reflogExpire`, `gc.reflogExpireUnreachable`, `gc.rerereResolved`,
`gc.rerereUnresolved`, `gc.worktreePruneExpire` set to `now` or to a period shorter than 14 days
(`3.days.ago`; the units `second`, `minute`, `hour`, `day`, `week`) are refused as `git-objects-prune`. Any other
key is read as a value.

**Process substitution as code.** When `<( … )` is the code of a shell, an interpreter, `source` or `.`
(`source <( … )`, `bash <( … )`), a body of literal `echo` or `printf` output is read as that code; any other body
that contains a word of any rule is refused as `command-too-complex`, because its output is known only when it runs.

**If you see `rm-recursive-glob-cwd-unknown`,** run the delete as a separate command or with a full path; this rule
mostly stops harmless commands.



**Repeat after a sandbox refusal (`sandbox-apply-exit-71-repeat`).** When a Bash command run through `sandbox-exec`
ends with `sandbox_apply: Operation not permitted` before its payload starts, with exit code 71 or with no exit code
in the result at all, the plugin records a
fingerprint of the command (an HMAC-SHA256 keyed with a random key of this installation, no text) and tells Claude so. Running the same command again in the same session
is then refused; the session is known only from the session id, so both events must carry it. The working folder and
the permission mode are neither stored nor compared. The command is compared after lines continued with a backslash are joined and spaces at its ends removed;
any other change passes. To allow the repeat, set
`GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=sandbox-apply-exit-71-repeat`; with `GUARDED_AUTO_SKILLS_MODE=shadow` the repeat
gets a warning instead of a refusal. The refusal arrives as `PostToolUse` or `PostToolUseFailure` on Bash; a Bash
result without the text `sandbox_apply` ends in the launcher without starting Python.

This event wiring was checked offline: events in the format of the Claude Code hooks reference were fed to the
installed launcher. It was not checked inside a live Claude Code session.

## Что блокирует защита

Перед выполнением команды Bash защита читает её текст. Если команда подпадает под одно из правил ниже,
она отклоняется, и Claude Code получает `[Guarded Auto Skills] blocked by rule <правило>`. Каждый пример таблицы прогнан через
установленный хук на Python 3.14 и Python 3.11: команда из третьего столбца отклонена этим правилом, команда из
четвёртого пропущена.

| Правило | Что останавливает | Пример, который останавливает | Похожая команда, которую пропускает |
|---|---|---|---|
| `rm-recursive-broad-target` | `rm -r` (с `-f` или без) корня, домашней папки, рабочей папки, её родителя или системной папки, в том числе шаблоном или списком, под который на этом диске попадает каждая запись такой папки (`rm -rf [a-z]*` в рабочей папке), а также любым шаблоном прямо в домашней папке (`rm -rf ~/D*`), что бы под него ни попадало | `rm -r ~` | `rm -rf ./build` |
| `rm-recursive-git-dir` | `rm -r` папки `.git` или пути внутри неё, в том числе шаблоном, который до неё дотянется, если оболочка подставляет имена с точкой в начале (`rm -rf ?git`) | `rm -rf .git` | `rm -rf .github` |
| `rm-recursive-unparsed-target` | `rm -r`, цель которого нельзя надёжно прочитать: переменная, подстановка команды, необычные знаки | `rm -rf $HOME/*` | `rm -f "$HOME/notes.txt"` |
| `rm-recursive-glob-cwd-unknown` | `rm -r` с относительным шаблоном после `cd` или другой команды в той же строке, когда папка неизвестна | `cd build && rm -rf *.o` | `rm -rf build/*.o` |
| `rm-recursive-glob-unbounded` | `rm -r` с шаблоном в имени папки, за которым идут ещё уровни (`*/x`), если эта папка — сама домашняя папка или лежит вне рабочей папки, вложенных папок домашней и временных папок `/tmp`, `/var/tmp`, `/var/folders` (также под `/private`) | `rm -rf /*/*/*/zz-nonexistent*` | `rm -rf build/*/*.o` |
| `rm-recursive-glob-too-wide` | `rm -r` с шаблоном, под который попадает больше 10 000 записей | `rm -rf ./wide/*` (10 001 файл) | `rm -rf ./small/*` (3 файла) |
| `rm-recursive-glob-budget-exceeded` | команда с `rm`, слишком длинная (больше 100 000 знаков) или слишком медленная (больше 2 секунд) для проверки | `echo <100 001 знак> && rm -rf build` | то же без `rm` |
| `find-delete` | `find … -delete` | `find . -name '*.tmp' -delete` | `find . -name '*.tmp' -print` |
| `find-exec-delete` | `find … -exec rm` (а также `rmdir`, `unlink`, `shred`, `git rm -f`, `-execdir`, `-ok`, `-exec sh -c 'rm …'`), `fd -x rm`, список файлов из `find`, `gfind`, `fd`, `fdfind`, `ls`, `gls`, `lsd`, `exa`, `eza`, `tree`, `locate`, `mdfind`, `rg --files`, `git ls-files` / `ls-tree` / `ls-remote` / `diff` / `diff-files` / `diff-index` / `status` / `grep` (также с `-z` / `-print0`), поданный каналом в `xargs`, который запускает `rm`, `rmdir`, `unlink`, `shred` или `srm` | `find . -type f -exec rm {} +` | `find . -type f -exec grep -l x {} +` |
| `interpreter-inline-delete` | встроенный код Python, Node, Deno, Bun, Perl, Ruby (и `irb`), PHP, Lua, R, Tcl (`tclsh`, `wish`, `expect`), Julia, Swift, awk, AppleScript или PowerShell, который вызывает удаление, передаёт удаляющую команду вызову запуска или запускает разрушительную команду, в написаниях из перечня *Код интерпретаторов, который читает защита* (команда в обратных кавычках, `qx(…)`, `%x(…)` или перед `| getline` в awk читается только как командная строка); в том числе поданный через heredoc, here-строку, канал, `< <( … )` или `/dev/stdin` | `python3 -c "import shutil; shutil.rmtree('build')"` | `python3 -c "import shutil; print(shutil.rmtree.__doc__)"` |
| `delegated-command-delete` | удаляющая файлы команда, переданная другой программе для запуска: настройка git из перечня *Настройки git, запускающие команду* (в том числе через `GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_n` / `GIT_CONFIG_VALUE_n` или `GIT_CONFIG_PARAMETERS`), ключ git (`rebase --exec`, `bisect run`, фильтры `filter-branch`, `difftool -x`, `grep -O`, `submodule foreach`) или одна из переменных `GIT_EDITOR`, `EDITOR`, `VISUAL`, `GIT_SEQUENCE_EDITOR`, `GIT_PAGER`, `PAGER`, `MANPAGER`, `LESSOPEN`, `GIT_SSH_COMMAND`, `GIT_SSH`, `GIT_ASKPASS`, `SSH_ASKPASS`, `GIT_EXTERNAL_DIFF`, `GIT_PROXY_COMMAND`, `BROWSER`, `PROMPT_COMMAND`, `BASH_ENV`, `ENV` | `git -c core.pager='rm -rf build' log` | `git -c core.pager='less -R' log` |
| `command-too-complex` | команда, которую защита не может дочитать до конца (вложенность глубже четырёх уровней через `bash -c`, `eval`, `$( … )` или heredoc, длиннее 100 000 знаков, больше 20 000 слов или не читается как команда оболочки), если в ней есть слово любого правила (`git`, `rm`, `rmdir`, `unlink`, `shred`, `xargs`, `find … -delete` или `-exec`, вызов удаления интерпретатора), в том числе после снятия кавычек (`g''it`), или если она запускает код, который защита не прочитала (оболочка, PowerShell, интерпретатор, awk, `osascript`, `eval`, `source`, подстановка команды на месте команды); для `rm -r` действуют его собственные правила | `echo $(echo $(echo $(echo $(echo $(git reset --hard)))))` | `echo $(echo $(echo $(echo $(echo $(date)))))` |
| `git-reset-hard` | `git reset --hard` | `git reset --hard` | `git reset --soft HEAD~1` |
| `git-checkout-discard` | `git checkout`, выбрасывающий изменения (`--` и после него путь, `-f` / `--force`, `-p` / `--patch`, `--pathspec-from-file`; без `-b`, `-B` и `--orphan`: путь, который есть в рабочей папке (не во вложенном коде), или широкий путь — `.`, `./`, `:`, `:/`, `*`, путь, начинающийся с `./`, `../`, `:/` или `:(`, или любое слово с `*`, `?` или `[`), `git switch -f` / `--discard-changes`, `git checkout-index -f` | `git switch --discard-changes main` | `git checkout -b feature` |
| `git-restore-worktree` | `git restore` рабочих файлов | `git restore .` | `git restore -S file.txt` |
| `git-clean-force` | `git clean` с `-f`, если это не пробный прогон (`-n`, `--dry-run`); любой `git clean` при `clean.requireForce` = false; установка `clean.requireForce` в false | `git clean -fd` | `git clean -fn` |
| `git-rm-force` | `git rm -f`, если это не пробный прогон | `git rm -f a.txt` | `git rm a.txt` |
| `git-mv-force` | `git mv -f` поверх существующего файла (не во вложенном коде и не с here-строкой) | `git mv -f a.txt b.txt` | `git mv a.txt c.txt` |
| `git-read-tree-reset` | `git read-tree --reset` | `git read-tree --reset -u HEAD` | `git read-tree HEAD` |
| `git-submodule-force` | `git submodule deinit -f`, `git submodule update -f` | `git submodule update --force` | `git submodule update --init` |
| `git-worktree-remove-force` | `git worktree remove -f` | `git worktree remove --force ../w` | `git worktree remove ../w` |
| `git-stash-drop` | `git stash drop` и `git stash clear` | `git stash drop` | `git stash list` |
| `git-branch-force-delete` | `git branch -D`, `-M`, `-C` или удаление вместе с force (`-df`, `-d -f`, `--delete --force`) | `git branch -D old-feature` | `git branch -d old-feature` |
| `git-tag-delete` | `git tag -d`, `git tag -f` (у тегов нет журнала ссылок) | `git tag -d v1` | `git tag v1` |
| `git-ref-delete` | `git update-ref -d` или `--stdin`, `git symbolic-ref -d` | `git update-ref -d refs/heads/b` | `git update-ref refs/heads/b HEAD` |
| `git-reflog-expire` | `git reflog expire` со сроком, отличным от `never`, `git reflog delete`, `git reflog drop`, `git refs migrate --no-reflog` | `git reflog expire --expire=now --all` | `git reflog expire --all` |
| `git-objects-prune` | `git gc --prune=<срок>`, отличный от `never`, `git prune`, `git repack -a -d` без `-A`, `-k` или `--cruft`, `gc.pruneExpire` или `gc.reflogExpire` = `now` | `git gc --prune=now` | `git gc` |
| `git-force-push` | `git push --force`, `-f` (также `-uf`), `--force-with-lease`, `--force-if-includes`, refspec с `+`, `git send-pack --force` | `git push origin +main` | `git push origin main` |
| `git-push-delete` | `git push --delete`, `-d`, refspec `:ветка`, `--mirror`, `--prune` | `git push origin :old` | `git push origin main` |
| `git-alias-unparsed` | псевдоним git (заданный через `-c`, раньше в той же команде или прочитанный из файла настроек git), текст которого не делится на слова, или псевдонимы, вложенные глубже, чем читает защита | `git -c alias.x="log 'oops" x` | `git -c alias.x="log --oneline" x` |

**Останавливается и то, что может быть безопасным:** любой `rm`, цель которого — переменная без кавычек, даже без
`-r` (`rm -f $HOME/notes.txt`, `rm -f $TMPDIR/x.log`): в переменной могут оказаться флаги. Возьмите переменную в
кавычки, и удаление без `-r` пройдёт (`rm -f "$HOME/notes.txt"`). С `-r` цель с переменной
останавливается и в кавычках (`rm -rf "$TMPDIR/x"`): защита не видит, куда она указывает. Напишите полный путь.

**Где защита читает команду.** В строке из нескольких команд (`;`, `&&`, `||`, `|`, `|&`, `&`, перевод строки,
строка, продолженная обратной косой чертой), внутри `( … )`, `{ …; }`, `$( … )`, обратных кавычек и подстановки
процесса (`<( … )`, `>( … )`, `=( … )` в zsh), в телах `if`, `while`, `until`, `for`, `select`, `case`, функции и
`coproc`, в zsh `repeat N …` и `for i (…) …`, после `!`. Во вложенном коде (`bash -c`, `sh -c`, `zsh -c`, `eval`,
`$( … )`, обратные кавычки, подстановка процесса, вызовы запуска в коде интерпретаторов) проверки, которым нужна
рабочая папка, не выполняются: `git checkout` существующего там пути и `git mv -f` поверх существующего файла. Обёртки `sudo`, `doas`, `env`, `command`, `builtin`, `exec`, `nohup`, `time`, `nice`, `timeout`, `stdbuf`, `caffeinate`,
`chronic`, `unbuffer`, `taskpolicy`, `arch`, `xcrun`, `noglob`, `nocorrect`, `xargs`, `-` в zsh пропускаются вместе со своими
ключами, и так же запускатели `poetry run`, `pipenv run`, `pdm run`, `rye run`, `hatch run`, `uv run`, `script`, `flock`, `sandbox-exec`, `repeat N` в zsh
и `coproc`. В любой команде каждое следующее слово, называющее git, оболочку, интерпретатор из строки
`interpreter-inline-delete`, `find`, `fd`, `eval`, `xargs`, `source`, `.`, `su`, `runuser`, `trap`, `watch`, `parallel`
или `osascript`, читается как начало команды, кроме команд, у которых слова — данные:
`echo`, `printf`, `[`, `[[`, `alias`, `apropos`, `compgen`, `complete`, `declare`, `export`, `getopts`, `hash`,
`help`, `history`, `info`, `local`, `man`, `printenv`, `read`, `readonly`, `test`, `tldr`, `type`, `typeset`,
`unalias`, `unset`, `whatis`, `whereis`, `which` (присваивание или значение `export`, `declare`, `local`,
`readonly`, `typeset`, где есть `rm -r` защищённой цели, всё равно отклоняется, см. *Известные ложные остановки*).
Читаются и аргументы-код: `trap '…' EXIT`, `watch '…'`,
`-c '…'` и `--command` у `su`, `runuser`, `sg`, `login`, `nsenter`, `chroot`, `script`, а у `flock` — перед
файлом блокировки,
`nix-shell --run '…'`, `nix … --command '…'`, `env -S '…'`,
переменные и настройки git, называющие команду (`GIT_EDITOR=…`, `PAGER=…`, `core.editor=…`). Имена программ
сравниваются без учёта регистра (`GIT`, `Rm`), как имена файлов в macOS. `#` в начале слова открывает комментарий,
его защита не читает. Код, поданный оболочке, интерпретатору, `source` или `xargs` (также с `-I{}` и `-0`) через
heredoc, here-строку (`<<<`) любого дескриптора (`bash 0<<< …`, `bash /dev/fd/3 3<<< …`, `exec {fd}<<< …; bash <&$fd`),
канал из `echo` или `printf` или `<( echo … )`, читается как команда. Heredoc, поданный любой другой программе, которая
не только читает данные (`cat`, `tee`, `grep`, `rg`, `head`, `tail`, `less`, `more`, `wc`, `sort`, `uniq`, `cut`, `tr`, `git`, `diff`,
`cmp`, `od`, `xxd`, `hexdump`, `base64`, `md5`, `md5sum`, `shasum`, `sha1sum`, `sha256sum`, `jq`, `yq`, `column`,
`fold`, `fmt`, `nl`, `tac`, `rev`, `printf`, `echo`, `paste`, `comm`, `join`, `strings`, `file`, `gzip`, `bzip2`,
`xz`, `zstd`, `pbcopy`, `xclip`, `mail`, `true`, `:`), тоже читается как команды, поэтому makefile, поданный
`make -f -` через heredoc, читается; here-строка или канал в такую программу — нет. Значения,
записанные буквально в той же команде, подставляются до проверки: строки `$'…'`, переменные, заданные в ней
(`X=--hard; git reset $X`, `${X:---hard}`, `cmd='…'; $cmd`), `set -- …` вместе с `"$@"`, массивы, `IFS=…`,
псевдонимы `alias`, заданные в ней, и вывод `echo` и `printf` в `$( … )` или обратных кавычках, а также
`$(cat <<'EOF' … EOF)`. Функция, заданная в той же команде (`g() { git "$@"; }; g reset --hard`), читается со своими
аргументами, а программа, связанная ссылкой или скопированная под другим именем в той же команде
(`ln -s "$(command -v git)" g; ./g …`), читается как та программа. `cd` раньше в той же
команде учитывается: то, что идёт после него, проверяется и в новой папке, а папка, в которой команда началась,
остаётся защищённой. Git читается через ключи `-c`, псевдонимы (заданные через `-c`, через `git config alias.…` раньше в той же
строке или уже записанные в вашей настройке git — её защита спрашивает `git config --get` с пределом в одну секунду),
настройки файла настроек git, который называют `HOME`, `XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`,
`GIT_CONFIG`, `-c include.path` или `-c includeIf.….path` с буквальным значением в команде (читаются, когда команда
пишет этот файл через `printf`, `echo`, `cat` или `tee` или когда он уже есть и не больше 64 КБ), настройки,
запускающие команду (ключи из перечня *Настройки git, запускающие команду*), команды, исполняющие код
оболочки (`submodule foreach`, `rebase -x`, `bisect run`, `filter-branch`), и форму `git-<команда>`. Длинные ключи git
читаются во всех сокращениях, которые принимает git 2.54 (`--ha` вместо `--hard`); какие сокращения git принимает,
измерено на самом git 2.54 (принятые формы — в `tests/data/git_abbrev.json`), а сокращение, которое git
отвергает как неоднозначное (`git push --forc`), не выполняется. Склеенные короткие ключи (`-qf`, `-xfd`) читаются
тоже. Каждая команда и ключ git, которые по руководству git теряют данные без вопроса, и каждая конструкция оболочки,
через которую может прийти команда, перечислены с правилом или причиной, по которой не ловятся, в
`tests/data/guard_catalog.json`; тесты идут по этому списку.

Аргументы по номеру после `sh -c '…'` подставляются (`$0`, `$1`, `"$@"`), короткие формы zsh для `if`, `while`,
`for` и `repeat` с `{ … }` читаются. Читаются и программы, которые сами запускают строку-команду: `pwsh -c`, `nu -c`,
`sqlite3 '.system …'`, `vim -c '!…'`, `tmux new '…'`, `lldb -o 'platform shell …'`. Настройки git, заданные через
окружение (`GIT_CONFIG_COUNT` с `GIT_CONFIG_KEY_n` и `GIT_CONFIG_VALUE_n`, `GIT_CONFIG_PARAMETERS`), читаются как `-c`.
Команда читается до первого знака NUL. Значение ключа, несущего текст (`-m`, `--message`, `--msg`, `--body`, `--title`, `--description`, `--notes`, `--note`, `--comment`,
`--subject`, `--summary`, `--text`; у git также `--grep`, `--format`, `--pretty`, `--author`, `--committer`, `--date`,
`--trailer`; у `curl` `-d`, `--data`, `--data-ascii`, `--data-binary`, `--data-raw`, `--data-urlencode`, `--json`, `-F`,
`--form`, `--form-string`, `-H`, `--header`, `-A`, `--user-agent`, `-e`, `--referer`, `-b`, `--cookie`, `-u`, `--user`,
`--url-query`; у `wget` `--post-data`, `--body-data`, `--header`, `-U` с отдельным значением, `--user-agent`, `--referer`), и here-строка в программу, которая только читает данные (`tee`, `cat`, `grep`), — данные, а не команда;
так же и `$(cat <<'EOF' … EOF)` в таком значении (`gh pr create --body "$(cat <<'EOF' … EOF)"`). Команда, которую
защита не может дочитать до конца (вложенность, длина, число слов, нечитаемая конструкция оболочки, две секунды
чтения), отклоняется, если вне таких значений-данных и вне heredoc в программы для данных в ней есть слово любого
правила: `rm` (отказ `rm-recursive-glob-budget-exceeded`), `rmdir`, `unlink`, `shred`, `srm`, `xargs`, `find -delete` /
`-exec` / `-ok`, git с любой подкомандой, кроме только читающих (`rev-parse`, `status`, `log`, `show`, `describe`, `ls-files`, `ls-tree`, `cat-file`, `show-ref`,
`for-each-ref`, `merge-base`, `name-rev`, `blame`, `shortlog`, `version`, `--version`, `diff`, `grep`,
`remote -v` / `show` / `get-url`), или вызов удаления из таблицы
перечня *Код интерпретаторов, который читает защита*; отказ —
`command-too-complex`. Так же отклоняется команда, в которой такое слово видно после снятия кавычек, обратных
косых черт, экранирования `$'…'` и подстановок `$` (`g''it reset --hard`), или которая запускает код, не
прочитанный защитой: оболочку, PowerShell, интерпретатор, awk, `osascript`, `eval` или `source` как программу
(также после `uv run` и подобных запускателей) или подстановку команды на месте команды. Эта упрощённая
проверка — эвристика по словам, а не полный разбор. Тесты проверяют, что она отклоняет каждую команду, которую
четыре набора регрессий записывают как отклонённую (8 495 команд), и набитые формы перечисленных классов; другие
написания этой проверкой не охвачены. Длинная команда из одних данных проходит.

**Код интерпретаторов, который читает защита.** Правило `interpreter-inline-delete` читает программы, способы подачи
кода и написания из этих списков. Другие написания внутри кода интерпретатора не распознаются.

| Программа (в любом регистре, также с путём) | Откуда читается код |
|---|---|
| `python`, `python3`, `python3.N`, `pypy`, `pypy3`, `ipython` | `-c КОД`, также в конце группы коротких ключей (`-Ic`); `-W`, `-X`, `-Q` берут значение; `-m` заканчивает чтение |
| `node`, `nodejs`, `bun`, `deno` | `-e`, `-p`, `-pe`, `--eval`, `--print` (также `=КОД`), `deno eval`; у `node`, `nodejs` и `bun` следующее слово — значение `-r`, `--require`, `--import`, `--loader`, `--experimental-loader`, `--input-type`, `--stack-size`, `--conditions`, `-C`, `--title`, `--env-file`, `--max-old-space-size`, `--disable-warning`, `--redirect-warnings`, `--unhandled-rejections`, `--dns-result-order` |
| `perl`, `ruby` | `-e`, у Perl также `-E`; несколько `-e` читаются как одна программа |
| `php` | `-r`, `--run`, `-B`, `--process-begin`, `-R`, `--process-code`, `-E`, `--process-end` |
| `lua`, `luajit` | `-e`; `-l` (у LuaJIT также `-j`) берёт значение |
| `Rscript`, `R`, `swift` | `-e` |
| `julia` | `-e`, `-E`, также `-qE` |
| `expect` | `-c` |
| `awk`, `gawk`, `mawk`, `nawk` | текст программы, `-e`, `--source` |
| `osascript` | каждый `-e`, AppleScript или, с `-l JavaScript`, JavaScript |
| `pwsh`, `pwsh-preview`, `powershell` | `-c`, `-Command` и его сокращения от `-com`, `--command`, `-CommandWithArgs`, `-cwa`, стандартный ввод при `-Command -`, `-File -` или без файла |
| `irb`, `tclsh`, `wish` | только способы из следующего абзаца |

Код любой программы этой таблицы читается и тогда, когда он приходит через heredoc, here-строку (`<<<`) любого
дескриптора, канал из `echo` или `printf`, `< <( echo … )`, `-` или `/dev/stdin`.

| Язык | Какие вызовы удаления читаются |
|---|---|
| Python | `shutil.rmtree`, `os.remove`, `os.unlink`, `os.rmdir`, `os.removedirs`, любой `.unlink(…)` или `.rmdir(…)` (`Path('x').unlink()`) и эти имена, импортированные из `os`, `shutil`, `pathlib` или `os.path` (`from os import remove as r`, также в скобках на нескольких строках) |
| Node, Bun, Deno | `fs.rm`, `fs.rmdir`, `fs.unlink`, также через `fs.promises`; любой `.rm(…)`, `.rmSync(…)`, `.rmdirSync(…)`, `.unlinkSync(…)`; имена `rm`, `rmSync`, `rmdir`, `rmdirSync`, `unlink`, `unlinkSync`, взятые из `fs`, `node:fs` или `fs/promises` через `require` или `import` (также под новым именем); `rimraf`, `rimraf.sync`, `Deno.remove`, `Deno.removeSync` |
| Perl | `unlink`, `rmdir`, `remove_tree`, `rmtree`; `unlink` и `rmdir` также без скобок перед `for`, `foreach`, `glob`, `map`, `grep`, `sort`, `keys`, `values`, `readdir` или в конце оператора |
| Ruby | `File.delete`, `File.unlink`, `Dir.delete`, `Dir.unlink`, `Dir.rmdir`, `FileUtils.rm`, `rm_f`, `rm_r`, `rm_rf`, `rmdir`, `rmtree`, `remove_dir`, `remove_entry`, `remove_entry_secure`, `remove_file`, `safe_unlink`, со скобками и без; эти имена без модуля после `include FileUtils`; `.rmtree`, `.unlink`, `.rmdir` без скобок; `Pathname(…)` или `Pathname.new(…)` с `.delete`, `.unlink`, `.rmtree`, `.rmdir`; `&File.method(:delete)` и `File.method(:delete).call` (также для `Dir`, `FileUtils`, `Pathname` и имён выше, кроме `safe_unlink`) |
| PHP | `unlink`, `rmdir`; `'unlink'` или `'rmdir'` первым аргументом `array_map`, `call_user_func`, `call_user_func_array` или `register_shutdown_function` либо записанные в переменную (`$f = 'unlink'`) |
| Lua | `os.remove` |
| R | `unlink`, `file.remove` |
| Julia | `rm` |
| Tcl | `file delete` |
| Swift, JavaScript for Automation | `.removeItem(…)`, `.removeItemAtPath`, `.removeItemAtURL`, `.removeItemAtPathError`, `.removeItemAtURLError` |
| PowerShell | команды `Remove-Item`, `ri`, `del`, `erase`, `rd`, `rmdir`, `rm`; `[IO.File]::Delete(…)`, `[IO.Directory]::Delete(…)` (также с `System.`); `.Delete(…)` у любого объекта |

В любом языке вызов удаления из таблицы читается, когда он вызван; когда он записан под другим именем и вызвано это
имя (`x = os.remove; x(…)`, `local r = os.remove`); когда он передан по имени в `map`, `starmap`, `imap`,
`imap_unordered`, `map_async`, `filter`, `forEach`, `each`, `apply`, `apply_async`, `submit`, `then` или `for_each`;
когда он записан как `getattr(obj, 'name')`, `obj.__dict__['name']`, `vars(obj)['name']` или `obj['name']` с именем
одним литералом; в скобках (`(os.remove)(…)`); через `.call(…)` или `.apply(…)` (JavaScript) или `.send(:name, …)`,
`.public_send`, `.__send__` (Ruby); с `::` Ruby вместо `.`; через модуль, переименованный `import os as o` или
`o = os` (также `shutil`, `subprocess`, `pathlib`, `fs`, `child_process`, `FileUtils`, `File`, `Dir`),
`__import__('os')` или `const f = require('fs')`; и через строку, продолженную обратной косой чертой. Строки Perl
`q(…)` и `qq(…)` читаются как строки.

Команда, запущенная из такого кода, читается как командная строка, когда это буквальная строка или список либо
кортеж буквальных строк, переданные: `system`, `popen`, `Popen`, `run`, `call`, `check_call`, `check_output`,
`getoutput`, `getstatusoutput`, `exec`, `execSync`, `execFile`, `execFileSync`, `spawn`, `spawnSync`, `shell_exec`,
`passthru`, `proc_open`, `pcntl_exec`, `doShellScript`, `execute` (`os.execute`), `system2`, `capture2`, `capture2e`,
`capture3`, `popen2`, `popen3` (`io.popen`), `pipeline`, семействам `execl…` / `execv…` и `spawnl…` / `spawnv…`,
`posix_spawn`, `posix_spawnp`; `system`, `exec` и `spawn` Ruby и Perl без скобок; `open` Perl с каналом в `sh`,
`bash`, `zsh`, `dash` или `ksh`; `print … | "sh"` в awk;
`do shell script "…"` в AppleScript; `exec` и `spawn` в Tcl; `Deno.Command('…', {args: […]})`; в PowerShell любая
команда, написанная в коде, `Invoke-Expression` / `iex` с буквальной строкой, которая читается как командная строка (команды удаления
PowerShell из таблицы внутри неё не читаются), и `Start-Process` с `-ArgumentList`.
Буквальная строка в коде читается как код, только если код ещё и исполняет код (`exec`, `eval`, `compile`,
`execfile`, `runpy`, `Function`, `instance_eval`, `class_eval`, `module_eval`, `load`, `loadstring`, `dostring`,
`include_string`, `evalfile`, `run_path`, `run_module`, `interp`) или вызывает запуск из списка выше; иначе текст вроде
`print('use os.remove(path) to delete a file')` — данные.

**Настройки git, запускающие команду.** Эти ключи читаются как команда, когда они заданы через `-c`, `git config`,
окружение (`GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS`) или файл настроек git, который называет команда: `alias.*`, `core.pager`, `core.editor`, `core.sshCommand`, `core.askPass`, `core.fsmonitor`, `core.hooksPath`,
`core.gitProxy`, `core.alternateRefsCommand`, `sequence.editor`, `pager.*`, `diff.external`, `diff.*.textconv`,
`diff.*.command`, `merge.*.driver`, `filter.*.clean`, `filter.*.smudge`, `filter.*.process`, `credential.helper`,
`credential.*.helper`, `gpg.program`, `gpg.*.program`, `difftool.*.cmd`, `mergetool.*.cmd`,
`uploadpack.packObjectsHook`, `remote.*.uploadpack`, `remote.*.receivepack`, `sendemail.sendmailCmd`,
`sendemail.toCmd`, `sendemail.ccCmd`, `sendemail.headerCmd`, `interactive.diffFilter`, `man.*.cmd`, `browser.*.cmd` и
`submodule.*.update` со значением, начинающимся с `!`. Псевдоним, который не начинается с `!`, читается как команда git,
в том числе когда он называет другой псевдоним. `gc.pruneExpire`, `gc.reflogExpire`, `gc.reflogExpireUnreachable`, `gc.rerereResolved`,
`gc.rerereUnresolved`, `gc.worktreePruneExpire` со значением `now` или сроком короче 14 дней
(`3.days.ago`; единицы `second`, `minute`, `hour`, `day`, `week`) отклоняются правилом `git-objects-prune`. Любой
другой ключ читается как значение.

**Подстановка процесса как код.** Когда `<( … )` — код оболочки, интерпретатора, `source` или `.` (`source <( … )`,
`bash <( … )`), тело из буквального вывода `echo` или `printf` читается как этот код; любое другое тело со словом
любого правила отклоняется как `command-too-complex`: его вывод известен только при запуске.

**Известные ложные остановки.** Эти безопасные команды отклоняются; перечень с примерами — в разделе
*Known false stops*:
- here-строка после `git checkout` читается как путь: `git checkout -- <<< x`, `git checkout <<< a.txt`
  (`git-checkout-discard`);
- `git repack --cruft` с here-строкой или с `-d` без `-a`: `git repack --cruft <<< x`, `git repack --cruft -d`
  (`git-objects-prune`);
- присваивание и `export`, `declare`, `local`, `readonly`, `typeset` со значением `rm -rf ~`: `X='rm -rf ~'`,
  `export X='rm -rf ~'` (`rm-recursive-broad-target`);
- `find` с `-name` или `-path`, где шаблон содержит `rm` с ключами: `find . -path '*rm -rf*' -print`,
  `find . -name '*rm -rf*' -print` (`rm-recursive-unparsed-target`); шаблон без ключей (`find . -name rm -print`)
  проходит;
- `wget -U=…` со знаком `=`: `wget -U='rm -rf ~' URL` (`rm-recursive-broad-target`); с отдельным значением
  (`wget -U 'rm -rf ~' URL`) проходит.

**Если видите `rm-recursive-glob-cwd-unknown`,** запустите удаление отдельной командой или с полным путём; это правило
в основном останавливает безобидные команды.



**Повтор после отказа песочницы (`sandbox-apply-exit-71-repeat`).** Когда команда Bash, запущенная через
`sandbox-exec`, заканчивается `sandbox_apply: Operation not permitted` до начала полезной работы — с кодом выхода 71
или вовсе без кода выхода в результате, —
плагин записывает отпечаток команды (HMAC-SHA256 со случайным ключом этой установки, без текста) и сообщает об этом Claude. Повтор той же команды в той же
сессии после этого отклоняется; сессия известна только по её идентификатору, поэтому он должен быть в обоих
событиях. Рабочая папка и режим разрешений не хранятся и не сравниваются. Команда сравнивается после склейки строк, продолженных обратной косой
чертой, и удаления пробелов по краям; любое другое изменение проходит. Разрешить повтор:
`GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=sandbox-apply-exit-71-repeat`; при `GUARDED_AUTO_SKILLS_MODE=shadow` повтор
получает предупреждение вместо отказа. Отказ приходит событием `PostToolUse` или `PostToolUseFailure` на Bash;
результат Bash без текста `sandbox_apply` заканчивается в лаунчере, Python не запускается.

Подключение этих событий проверено офлайн: установленному лаунчеру подавались события в формате справочника
хуков Claude Code. Внутри живой сессии Claude Code оно не проверялось.

## Reminders against mistakes

On every prompt the guard looks for words of eight kinds of work. When it finds them, it adds a short reminder to
the session's context, under the heading *Guarded Auto Skills reminders (not proof and not a block)*. A reminder never
blocks a prompt. Several reminders can come at once. Prompts shorter than 12 characters (not counting spaces) get none.

A reminder comes only when the prompt is about work: besides the words below it names something of software, data or
research work (code, a repository, tests, a script, a file name, logs, a dataset, an experiment; the full word list is `WORK_ANCHOR`
in `plugin/hooks/guard/guard_hook.py`), or it
uses the reminder's own work term (CTL-002 refactor or commit; CTL-003 dependencies, milestones, deliverables;
CTL-005 checking a formula, a calculation or a p-value; CTL-006 verifying the sources; CTL-007 a review; CTL-008 a
crash, a timeout, a rerun). An everyday prompt with the same words mostly gets none. The patterns were fixed first and everyday prompts with
trigger words were written later: of 50 held-out prompts written after them, 6 do get a reminder (a camping trip's lessons learned, a book club
review going in circles, the history of Napoleon's mistakes, refactoring a meal plan or a CV, a washing machine that
crashed; `tests/data/heldout_reminders_and_hints.json`, held out: the patterns were not tuned on it).

| Id | Comes when the prompt is about | Example words (English / Russian) | What it reminds |
|---|---|---|---|
| CTL-001 Automation | hooks, automation, configuration | hook, automation, skill hint, configuration, OAuth / хук, автоматизация, конфигурация, аутентификация | configuration is not activation: check that it really loads, its log and a new session; a failing external check or sign-in must be visible |
| CTL-002 Change | changing code | fix, implement, edit, change, patch, refactor, commit, merge / исправь, реализуй, правка, патч, рефакторинг, коммит | read the current state and the diff first, keep other people's edits, make the smallest change, show test evidence |
| CTL-003 Completeness | plans and finished work | plan, roadmap, deliverable, dependency, milestone, complete, finish / план, зависимости, этап, результат, заверши | fix the scope, the outputs and when it is done; check dependencies for cycles; check the answer against every item of the task |
| CTL-004 Error history | past mistakes and transcripts | transcript, memory, lessons learned, history or log of errors, past mistakes / транскрипт, память, история или журнал ошибок, прошлые ошибки (not a single error: «fix the error» / «исправь ошибку») | keep where each case came from and its status; a missing record is not a missing error; one episode is not a rule for everything |
| CTL-005 Math | formulas and statistics | math, formula, equation, theorem, proof, statistic, p-value / формула, уравнение, теорема, статистика, расчёт | before running, write the formula, its units and the denominator; recompute the key number independently; look for leakage and overfitting |
| CTL-006 Sources | research and checking facts | audit, research, source, citation, evidence, verify, fact-check / аудит, исследование, источник, цитата | keep what was seen apart from what was inferred; check the primary source and its date; link each claim to its evidence |
| CTL-007 Closure | a review or acceptance that goes in circles | a word like project, review, acceptance, criteria together with again, stuck, loop, not accepted, new findings / проект, ревью, приёмка вместе с «по кругу», «снова», «не принят» | freeze the version and a finite list of criteria; each round must reduce the open problems; a new requirement goes to the next version |
| CTL-008 Repeating a failure | running a failed command again | retry, rerun, repeat, run/try/start it again, once more together with fail, error, crash, same command / повтори, перезапусти, запусти/попробуй ещё раз или снова вместе с «ошибка», «упал», «сбой», «ту же команду» | do not repeat the same action after the same result without something new — a changed state, new evidence or a new idea; otherwise stop and look for the cause |

Each reminder was checked through the installed hook with Python 3.14 and 3.11: it comes on an English and a Russian
example prompt, does not come on an unrelated prompt, and stays silent when switched off.

- Turn off one reminder: `GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=CTL-005` (several: separated by commas).
- Turn off all reminders and the guard: `GUARDED_AUTO_SKILLS_MODE=off`.

**At the start of a session** (`SessionStart`: a new session, `--resume`, `/clear`, compaction) the guard adds a short
note: the reminders are advisory, the guard refuses only the listed commands and is not a full safety boundary, a
sandbox refusal speaks only about its own environment, and the CTL-008 reminder — repeat a failed action unchanged
only after an explicit change of state or environment, new evidence or a new hypothesis. With
`GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=CTL-008` the note comes without that reminder.

This event wiring was checked offline: events in the format of the Claude Code hooks reference were fed to the
installed launcher. It was not checked inside a live Claude Code session.

## Напоминания против ошибок

На каждом запросе защита ищет слова восьми видов работы. Если находит, добавляет в контекст сессии короткое
напоминание под заголовком *Guarded Auto Skills reminders (not proof and not a block)*. Напоминание никогда не
блокирует запрос. Может прийти несколько сразу. Запросы короче 12 знаков (без пробелов) напоминаний не получают.

Напоминание приходит, только если запрос о работе: кроме слов из таблицы, в нём названо что-то из программной,
информационной или исследовательской работы (код, репозиторий, тесты, скрипт, имя файла, логи, датасет, эксперимент; полный перечень слов — `WORK_ANCHOR` в
`plugin/hooks/guard/guard_hook.py`) или есть собственный рабочий термин напоминания (CTL-002 рефакторинг или коммит; CTL-003 зависимости,
вехи; CTL-005 проверка формулы, расчёта или p-value; CTL-006 проверка источников; CTL-007 ревью; CTL-008 сбой,
тайм-аут, перезапуск). Бытовой запрос с теми же словами напоминания обычно не получает. Шаблоны были зафиксированы
раньше, бытовые запросы со словами-триггерами написаны позже: из 50 отложенных, написанных после них, напоминание
получают 6 (уроки прошлого похода,
книжный клуб «по кругу», история ошибок Наполеона, рефакторинг меню или резюме, стиральная машина, которая упала;
`tests/data/heldout_reminders_and_hints.json`, отложенный набор: шаблоны на нём не подстраивались).

| Код | Приходит, когда запрос о | Слова-примеры (английский / русский) | О чём напоминает |
|---|---|---|---|
| CTL-001 Автоматизация | хуках, автоматизации, настройках | hook, automation, skill hint, configuration, OAuth / хук, автоматизация, конфигурация, аутентификация | настройка — ещё не включение: проверить, что действительно загружается, журнал и новую сессию; сбой внешней проверки или входа должен быть виден |
| CTL-002 Изменение | правке кода | fix, implement, edit, change, patch, refactor, commit, merge / исправь, реализуй, правка, патч, рефакторинг, коммит | сначала прочитать текущее состояние и diff, сохранить чужие правки, сделать наименьшее изменение, показать свидетельство тестов |
| CTL-003 Полнота | планах и законченной работе | plan, roadmap, deliverable, dependency, milestone, complete, finish / план, зависимости, этап, результат, заверши | зафиксировать объём, результаты и условие готовности; проверить зависимости на циклы; сверить ответ с каждым пунктом задачи |
| CTL-004 История ошибок | прошлых ошибках и транскриптах | transcript, memory, lessons learned, history or log of errors, past mistakes / транскрипт, память, история или журнал ошибок, прошлые ошибки (не отдельная ошибка: «fix the error» / «исправь ошибку») | хранить происхождение и статус каждого случая; нет записи — не значит нет ошибки; один эпизод — не правило для всего |
| CTL-005 Математика | формулах и статистике | math, formula, equation, theorem, proof, statistic, p-value / формула, уравнение, теорема, статистика, расчёт | до запуска выписать формулу, единицы и знаменатель; независимо пересчитать ключевое число; искать утечку и подгонку |
| CTL-006 Источники | исследованиях и проверке фактов | audit, research, source, citation, evidence, verify, fact-check / аудит, исследование, источник, цитата | отделять увиденное от выведенного; проверить первоисточник и его дату; связать каждое утверждение с его свидетельством |
| CTL-007 Завершение | ревью или приёмке, идущей по кругу | слово вроде project, review, acceptance, criteria вместе с again, stuck, loop, not accepted, new findings / проект, ревью, приёмка вместе с «по кругу», «снова», «не принят» | заморозить версию и конечный список критериев; каждый круг обязан уменьшать число открытых проблем; новое требование — в следующую версию |
| CTL-008 Повтор сбоя | повторном запуске упавшей команды | retry, rerun, repeat, run/try/start it again, once more вместе с fail, error, crash, same command / повтори, перезапусти, запусти/попробуй ещё раз или снова вместе с «ошибка», «упал», «сбой», «ту же команду» | не повторять то же действие после того же результата без нового — изменённого состояния, нового свидетельства или новой догадки; иначе остановиться и искать причину |

Каждое напоминание проверено через установленный хук на Python 3.14 и 3.11: приходит на английском и русском
примере, не приходит на постороннем запросе и молчит, когда выключено.

- Выключить одно напоминание: `GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=CTL-005` (несколько — через запятую).
- Выключить все напоминания и защиту: `GUARDED_AUTO_SKILLS_MODE=off`.

**При старте сессии** (`SessionStart`: новая сессия, `--resume`, `/clear`, сжатие контекста) защита добавляет
короткую заметку: напоминания носят совещательный характер, защита отклоняет только перечисленные команды и не
является полной границей безопасности, отказ песочницы говорит только о своей среде, и напоминание CTL-008 —
повторять упавшее действие без изменений только после явной смены состояния или среды, нового свидетельства или
новой гипотезы. При `GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=CTL-008` заметка приходит без этого напоминания.

Подключение этих событий проверено офлайн: установленному лаунчеру подавались события в формате справочника
хуков Claude Code. Внутри живой сессии Claude Code оно не проверялось.

## Skills

Skills load automatically. Claude Code opens a skill when your task fits its description; you can also call one yourself as
`/guarded-auto-skills:<name>`. `detection-report` opens only when you call it. Each skill has an English (`SKILL.md`)
and a Russian (`SKILL.ru.md`) text. The text in the table is the skill's own description.

**The skill list at session start.** A second `SessionStart` hook prints `plugin/hooks/skills-list.txt`: one line per
skill (its name and the "Use when …" sentence of its own description, word for word) and the instruction to check the
list before starting a task, open the skill whose line fits, follow its steps and name it in the answer. Claude Code
adds this text to the context of every session (start, resume, `/clear`, compaction). It is 8,358 characters;
a test keeps it under 10,000, because Claude Code moves longer hook text to a file. No Python is started for it and
nothing is written. Whether a skill is then opened is decided by Claude in the session; the list makes every skill visible, it
does not force one open. Checked offline: the launcher's output for this event, line by line against each skill's
description; not in a live Claude Code session. Turn it off with `GUARDED_AUTO_SKILLS_SKILL_LIST=off`.

The optional skill hint (see *Skill hints*, off by default) is measured on whole prompt sets, not per skill. Whether it names a
particular skill depends on the wording of the prompt, so the table marks no skill as "hinted" or "not hinted".

<!-- skills-table en -->
| Skill | What it does and when it opens |
|---|---|
| `background-run-hygiene` | Launch a long run in the background, collect its outcome and leave no hanging processes — no home-made wait loops, no exit code lost in a pipeline, cleanup after a process is killed. Use when starting CI, a full regression suite, a sweep or a long audit, on questions like "is the run going?", "how much is left", "what is in the background", and after pkill or an interrupted run. |
| `claude-code-hook-guard` | Write and verify a Claude Code safeguard hook that fires at the right moment, does not stay silent on the real case and does not block the user's message by mistake. Use when a rule is made mechanical through a Stop, SessionStart or UserPromptSubmit hook, and when writing or fixing such a hook and its tests. |
| `claude-md-hygiene` | Check an edit to CLAUDE.md for divergence from reality — hard-coded numbers, facts instead of links, dead paths, rules with no enforcer. Use on any request to write or add a rule, protocol or property to CLAUDE.md, and when integrating a module, field or new object. |
| `derivation-self-attack` | Nine attacks on your own mathematical derivation before you rely on it. Use in research when a formula, correction, threshold or law has been derived and you need to try to refute it, find an error in the derivation, or check whether a correction was fitted to the answer. |
| `detection-report` | Build the guarded-auto-skills detection report - a read-only summary, without any model call, of the commands the guard blocked, the reminders it gave and the guard's own health, as one queue of probable errors where every unavailable source is shown as unknown with its reason. Use when the user asks what the guard caught, for a guard or detection report, or whether the guard is working. Do not use to review code, to run tests, or to change any guard setting. |
| `downgrade-verdict-check` | Check a verdict of "does not work / refuted / no effect / nothing proven" and any downgrade of your own result before recording it or answering. Use after an audit of a method or finding that ends in a rollback or shadow-only status, and when asked what good has actually been proven or why everything comes down to zero. |
| `effective-sample-size` | Choose the unit of analysis and compute the effective number of independent observations before intervals, p-values and conclusions. Use when observations are few and a denser stream is sought, when computing over a pool of objects, windows, adjacent time steps, analogues, autocorrelated series, or a bootstrap. |
| `external-source-error-diagnosis` | Diagnose a persistent error from an external data API as a property of the data, not an outage — bisect the request size, detect end of history, keep a registry of absent data, fall back to another source only with a passport. Use when a source answers 500 or 400 again and again and a column silently never appears in the stored data. |
| `extract-session-transcript` | Extract the dialogue of a past Claude Code session from its jsonl transcript into readable markdown — messages and replies without tool results or system inserts. Use when you need to save, reread or analyse a past session's conversation, or find the user's messages or data the user pasted. |
| `fair-comparison-design` | Fairly compare a filter rule with acting on every event, or two forecasting procedures — a skip scored as outcome 0 over all events, an unconditioned control, equal admission rules and warm-up. Use in research and forecasting when comparing a filter rule, models or pipelines by cumulative score, per-event score or log score. |
| `formula-number-legitimacy` | Check the legitimacy of every number in a formula or threshold — derivable, a convention, or measured on data — and replace the measured ones with a computing mechanism. Use before publishing or implanting a formula, correction, quantile or threshold in research or production code. |
| `git-parallel-sessions` | Commit in a repository where other sessions work in parallel — right when a patch is ready, only your own files, no git add -A, and what to do when edits disappear. Use on any request to commit (including "save and commit"), and before reset, clean, stash. |
| `guard-blocked-command` | What to do when the guarded-auto-skills hook denies a shell command ("[Guarded Auto Skills] blocked by rule ..."). Use when a Bash call was refused by the guard for git reset --hard, git clean, git checkout of paths, git stash drop/clear, rm -rf of a broad target, find -delete, or inline interpreter code that deletes files. Do not use for ordinary permission prompts, failing tests, or sandbox errors unrelated to the guard. |
| `instrument-calibration` | Calibrate a measuring instrument (detector, estimator, validation scheme) on planted cases so that the calibration proves what it has to prove. Use in time-series and data research before reporting a number or a not-found verdict, when calibration on synthetic data has passed and the instrument is about to be called verified. |
| `live-archive-repair` | Safely edit a live data archive (source tables, journals, state files) — copy, journal and provenance before the swap, derived columns, consequences of a rollback. Use when you need a top-up, overwrite, backfill, merge, rollback or migration of a file that a live long-running process writes. |
| `live-restart-verification` | Restart a live process (a long-running process, a service, a background daemon) after a code edit and verify the edit is actually live — the code-version field (e.g., a commit hash) in the state snapshot, a log line, a journal entry, a new field. Use when an edit to the code of a live process or its layers does not reach production without a restart. |
| `math-before-run` | Finish the mathematical part before the run — model, assumptions, predicted number, refutation condition, required resolution and controls before the data, outcome recorded in a log of predictions. Use before a computation or experiment on historical data and time series or a deterministic model computation, on "I'll just look at the data", on a negative result. |
| `measure-corpus-norm` | Answer a question about the norm with a census of a corpus using your own script, not a quote from a guide or blog — selection rule before counting, distribution with quartiles. Use when asked what the norm is, how much is usual, how many X there should be, how others do it — length, share, counts in code, texts or data. |
| `measurement-as-instrument` | Turn a measurement into an instrument in the project's toolkit — refusal on an unknown target, per-target breakdown, non-zero exit code on an empty run. Use when writing a measurement, sweep or per-target run script whose number will go into a report, or when the same number came out for different inputs. |
| `method-regime-before-tool` | Choose a method by the regime of the case, not by familiarity; before a statistical filter, ask whether a direct check exists. Use when comparing methods, applying a multiple-comparison correction or a confidence threshold, or weeding out false findings or review comments by their count, when a finding can be checked by reproducing it. |
| `mutation-run-scoring` | Score a mutation run honestly — generated mutations, a separate process per mutant, fresh bytecode, three numbers, a crash is not a kill. Use when running mutation testing, computing the share of killed mutants, or assessing the strength of tests or guards. |
| `open-first-result-of-long-run` | Report on the progress of a long background run from an opened result, not from its pace — wait for and open the first unit of output. Use on questions like "is the work going?", "where is the background job now?", "how much is left", when launching audits, sweeps or a batch of agents, and when waiting for an event in a log. |
| `panel-as-instrument` | Check a panel of raters (blind readers, delegated reviewers, automated panels) as a measuring instrument — scale ceiling, strictness spread, presentation order, blinding, ecological A/B. Use when texts, versions, model answers, solutions or other outputs are rated by a panel of readers or judges in a paired or A/B trial. |
| `proxy-success-check` | Check that success is measured on the subject itself, not on a convenient proxy, and that an acceptance rule does not improve when you stop looking. Use before reporting done or works on the strength of a flag, a field or a green test, and when writing an acceptance condition on precision, cost per finding or number of runs. |
| `report-from-ledger` | Build a report with numbers and findings by generating it from a single source — the run ledger or a status file — rather than by retelling. Use when writing a report on an audit, a study or a measurement, when the numbers already sit in artifacts, when several documents describe one result, or when a report for an external reader is needed. |
| `research-implantation-completeness` | Bring research results into the production system (logic, checks, thresholds) completely and justify the fallback for objects without calibration. Use when research has produced several applicable results, some objects have no threshold of their own, the report says "safe", or a new core replaces the old one. |
| `research-report-compliance` | Check a research statistical report against the reporting rules before submission — N_eff and interval, multiple-testing correction over the whole family, flow or stock, permutation p as (k+1)/(N+1), claim statuses, biases. Use when submitting, auditing or revising reports with correlations, p-values, ratio metrics and other performance metrics. |
| `research-result-revalidation` | Re-validate a research result before relying on it — run the script instead of reading the report, check it with its own code, mark it UNTESTED after the data are fixed, and recompute with a block bootstrap. Use in research before citing or implanting a result, and after the data have been rebuilt. |
| `root-cause-protocol` | The protocol to complete before saying "the cause is found" — counterfactual by intervention, two competitors, the mechanism that should have prevented the failure, a check against project notes. Use when analysing a failure, a silent script, missing data or an effect in research, and before reporting "the cause is …" or "the source is to blame". |
| `run-evidence-file` | Save a run's output so that it remains evidence — a separate immutable file per run, with a run label, a header, and full output on a red outcome. Use when a run of tests, gates, calibration or a measurement writes its result to a file a report will later cite; when a repeated run writes to the same file; when a conclusion about the cause is drawn from an empty stderr or from a line missing in the output. |
| `safe-code-change` | Change and delete live code with proof that behaviour did not change — a copy in backups, reading the whole range, a literal reference from the diff, a runtime run and an output hash. Use for refactoring, extracting a function, deleting dead code, or a claim that behaviour did not change. |
| `series-finding-controls` | Separate a real finding in a time series from one produced by the spectrum or the processing — phase-randomized surrogates, the Slepian form, the linear budget of extremes. Use when a cycle, period, resonance, significant peaks, a precursor pattern before an event, or a risk-predictor metric has been found in a data series. |
| `shared-file-writers-and-locks` | Diagnose a shared file written by several processes and a flock lock that stopped protecting it — find every writer by the file name, compare the lock's inode. Use when a race or corruption of an archive or journal is suspected, two instances of a long-running process are running, or a lock is being fixed or added. |
| `silent-failure-diagnosis` | Find a silent failure in a live system — status OK and the file in place, while a layer, loader or journal stopped working long ago; a layer health guard. Use when data stops updating under a green status, the blame is put on the source, or a health check or a new check is being written. |
| `skill-visibility-check` | Check that a Claude Code skill is visible in sessions started from different folders and opens on its own task. Use after adding or editing a skill in a skills folder, when setting up ~/.claude/skills or .claude/skills, and on questions like "does Claude see the skill", "why doesn't the skill trigger", "in which folders is the skill available". |
| `small-sample-number-refusal` | Do not report a proportion or probability from a small number of observations — always the Wilson interval, the point hidden below a derived threshold, a coverage threshold on the one-sided bound. Use when a proportion, success rate, coverage or probability is computed from a few runs in an accumulator, check or report. |
| `surviving-mutant-diagnosis` | Diagnose a surviving mutant before any edit — dead code, an equivalent mutation, a blind test, or an earlier check that masks the property. Use when a mutation run shows a surviving mutant even though a test for that property exists and is green. |
| `test-isolation-from-live-state` | Isolate a test or verification script from live logs and state files, and compare them before and after the run. Use when a test calls a function that writes files, logs, databases or external services, when it substitutes HOME, paths or the environment, or when synthetic records turn up in a live log. |
| `test-proves-property` | Check that a test or guard proves the declared property rather than going green for another reason. Use when writing a test, a property-based test, a guard or a refusal check, before saying tests pass or the item is closed, and when investigating a falsely green test. |
| `threshold-from-method` | Derive a number for acceptance or stopping (a done threshold, an allowed residual, a false-positive limit, a number of observations) from the established method for that kind of quantity and from rules already accepted in the work, instead of asking a person for it. Use when finishing work, stopping a loop, accepting an instrument or defining done needs a number and you are tempted to ask which number to take. |
| `unexplained-red-run` | Make an unexplained red run investigable — save the full output of the failed stage to disk and verify this by sabotage. Use when a check or CI went red once while reruns are green, a test is flaky, a failure does not reproduce and its output was not saved. |
| `vendoring-outward-paths` | Check outward paths after copying or moving modules — find the root by a marker, verify real access to the resource, keep one copy of the path rule. Use when vendoring, moving a directory, changing tree depth or module resolution order (sys.path and its analogues), or when a key, config or directory cannot be found after a move. |
| `work-scope-guard` | Do not invent work nobody asked for — before each new piece of work, name the item of the task or plan it closes. Use in multi-step work against a plan or list of items, before starting a new module, check, property, "improvement for accuracy" or a question with options, and when the result the piece depends on is not yet known. |
<!-- /skills-table en -->

## Навыки

Навыки загружаются автоматически. Claude Code открывает навык, когда задача подходит под его описание; можно вызвать и
самому: `/guarded-auto-skills:<имя>`. `detection-report` открывается только по вызову. У каждого навыка есть английский
(`SKILL.md`) и русский (`SKILL.ru.md`) текст. Текст в таблице — собственное описание навыка.

**Список навыков в начале сессии.** Второй хук `SessionStart` печатает `plugin/hooks/skills-list.txt`: по строке на
навык (имя и дословно фраза «Use when …» из его описания) и указание сверяться со списком перед задачей, открывать
навык, чья строка подходит, выполнять его шаги и называть его в ответе. Claude Code добавляет этот текст в контекст
каждой сессии (старт, продолжение, `/clear`, сжатие). 8 358 знаков; тест держит его короче 10 000,
потому что более длинный текст хука Claude Code убирает в файл. Python для этого не запускается, ничего не пишется.
Откроет ли Claude навык, решает сама
сессия: список делает видимым каждый навык, но не открывает его принудительно. Проверено без живого Claude Code: вывод
запускателя на это событие построчно сверен с описанием каждого навыка. Выключается `GUARDED_AUTO_SKILLS_SKILL_LIST=off`.

Необязательная подсказка навыков (см. *Skill hints*, по умолчанию выключена) измерена на целых наборах запросов, а не
по навыкам. Назовёт ли она конкретный навык, зависит от формулировки запроса, поэтому таблица не помечает навыки как
«подсказывается» или «не подсказывается».

<!-- skills-table ru -->
| Навык | Что делает и когда открывается |
|---|---|
| `background-run-hygiene` | Запустить длинный прогон в фоне, взять его исход и не оставить висящих процессов — без самодельных циклов ожидания, без потери кода возврата в конвейере, с уборкой после снятия процесса. Применять при запуске CI, полного набора регрессий, перебора параметров, долгого аудита, при вопросах «прогон идёт?», «сколько осталось», «что там в фоне», а также после pkill или прерванного прогона. |
| `claude-code-hook-guard` | Написать и проверить хук-предохранитель Claude Code, который срабатывает в нужный момент, не молчит на настоящем случае и не блокирует сообщение пользователя по ошибке. Применять, когда правило делают механическим через хук Stop, SessionStart или UserPromptSubmit, пишут или чинят такой хук и его тесты. |
| `claude-md-hygiene` | Проверить правку CLAUDE.md на расхождение с реальностью — жёсткие числа, факты вместо ссылок, мёртвые пути, правила без исполнителя. Применять на любую просьбу записать или добавить в CLAUDE.md правило, протокол или свойство, при внедрении модуля, поля, нового объекта. |
| `derivation-self-attack` | Девять атак на собственную математическую выкладку до того, как на неё опираться. Применять в исследованиях, когда выведена формула, поправка, порог или закон и нужно «попробовать опровергнуть», найти ошибку в выводе, проверить, не подогнана ли поправка. |
| `detection-report` | Собрать отчёт об обнаружениях guarded-auto-skills — сводку только для чтения, без вызова модели, о командах, которые заблокировал предохранитель, о напоминаниях, которые он выдал, и о здоровье самого предохранителя, одной очередью вероятных ошибок, где каждый недоступный источник показан как неизвестный с причиной. Применять, когда пользователь спрашивает, что поймал предохранитель, просит отчёт предохранителя или отчёт об обнаружениях, или спрашивает, работает ли предохранитель. Не применять для ревью кода, запуска тестов или изменения любой настройки предохранителя. |
| `downgrade-verdict-check` | Проверить вердикт «не работает / опровергнуто / эффекта нет / ничего не доказано» и самопонижение своего результата до записи и ответа. Применять после аудита метода или находки с откатом или статусом «только наблюдение» и когда спрашивают, что хорошего доказано, почему всё сводится к нулю. |
| `effective-sample-size` | Выбрать единицу анализа и посчитать эффективное число независимых наблюдений до интервалов, p-value и вывода. Применять, когда наблюдений мало и ищут более частые наблюдения, считают по пулу объектов, окнам, соседним шагам времени, аналогам, автокоррелированным рядам, бутстрапу. |
| `external-source-error-diagnosis` | Разбор постоянной ошибки внешнего API данных как свойства данных, а не сбоя — бисекция размера запроса, конец истории, реестр отсутствующих, фолбэк на другой источник только с записью источника в данных. Применять, когда источник раз за разом отвечает 500 или 400 и колонка молча не появляется в сохранённых данных. |
| `extract-session-transcript` | Извлечь диалог прошлой сессии Claude Code из jsonl-транскрипта в читаемый markdown — реплики и ответы без результатов инструментов и служебных врезок. Применять, когда нужно сохранить, перечитать или разобрать разговор прошлой сессии, найти реплики пользователя или вставленные им данные. |
| `fair-comparison-design` | Честно сравнить правило-фильтр с действием на каждом событии или две прогнозные процедуры — пропуск как исход 0 по всем событиям, контроль без условия, равные допуск и прогрев. Применять в исследованиях и прогнозировании, когда сравнивают правило-фильтр, модели или конвейеры обработки по накопленному счёту, счёту на событие, логскору. |
| `formula-number-legitimacy` | Проверить законность каждого числа в формуле или пороге — выводимое, договорённость или измерено на данных — и заменить измеренное механизмом вычисления. Применять перед публикацией или внедрением формулы, поправки, квантиля, порога в исследовании или рабочем коде. |
| `git-parallel-sessions` | Коммит в репозитории, где параллельно работают другие сессии — сразу по готовности, только свои файлы, без git add -A, что делать при пропаже правок. Применять на любую просьбу закоммитить (в том числе «сохрани и закоммить»), перед reset, clean, stash. |
| `guard-blocked-command` | Что делать, когда хук guarded-auto-skills отказывает в shell-команде («[Guarded Auto Skills] blocked by rule ...»). Применять, когда вызов Bash отклонён предохранителем за git reset --hard, git clean, git checkout путей, git stash drop/clear, rm -rf по широкой цели, find -delete или встроенный код интерпретатора, удаляющий файлы. Не применять к обычным запросам разрешений, падающим тестам или ошибкам песочницы, не связанным с предохранителем. |
| `instrument-calibration` | Откалибровать измерительный прибор (детектор, оценщик, схему валидации) на заложенных случаях так, чтобы калибровка доказывала нужное. Применять в исследованиях рядов и данных перед числом или выводом «не найдено», когда калибровка на синтетике прошла и прибор хотят назвать проверенным. |
| `live-archive-repair` | Безопасная правка рабочего архива (таблицы источника, журналы, файлы состояния) — копия, журнал и провенанс до подмены, производные колонки, последствия отката. Применять, когда нужна дозаливка, перезапись, backfill, склейка, откат или миграция файла, который пишет живой долгоживущий процесс. |
| `live-restart-verification` | Перезапуск живого процесса (долгоживущий процесс, сервис, фоновый демон) после правки кода и проверка, что правка действительно в работе — поле версии кода (например, хэш коммита) в снимке, строка лога, запись в журнале, новое поле. Применять, когда правка кода живого процесса или его модулей без перезапуска не попадает в работу. |
| `math-before-run` | Довести математическую часть до прогона — модель, предпосылки, предсказанное число, условие опровержения, требуемое разрешение и контроли до данных, исход в журнале предсказаний. Применять перед расчётом или экспериментом на исторических данных и рядах или детерминированным расчётом модели, при «посмотрю на данных», при отрицательном итоге. |
| `measure-corpus-norm` | Ответить на вопрос о норме переписью корпуса своим же скриптом, а не цитатой пособия или блога — правило отбора до пересчёта, распределение с квартилями. Применять, когда спрашивают какая норма, сколько обычно, сколько должно быть X, как у других — длина, доля, счёт в коде, текстах или данных. |
| `measurement-as-instrument` | Сделать замер прибором в наборе инструментов проекта — отказ на неизвестной цели, разбивка по целям и ненулевой код на пустом прогоне. Применять, когда пишется скрипт замера, перебора параметров или прогона по цели, число пойдёт в доклад, одно и то же число вышло при разных входах. |
| `method-regime-before-tool` | Выбрать метод по режиму случая, а не по знакомости; до статистического фильтра спросить, есть ли прямая проверка. Применять при сравнении методов, поправке на множественность, пороге уверенности, отсеве ложных находок или замечаний по их числу, когда находку можно проверить воспроизведением. |
| `mutation-run-scoring` | Честно посчитать мутационный прогон — сгенерированные мутации, отдельный процесс, свежий байткод, три числа, авария не убийство. Применять, когда запускается мутационное тестирование, считается доля убитых мутантов, оценивается сила тестов или сторожей. |
| `open-first-result-of-long-run` | Отвечать о ходе длинного фонового прогона по открытому результату, а не по темпу — дождаться и открыть первую единицу результата. Применять на вопросы «работа идёт?», «где сейчас фоновый?», «сколько осталось», при запуске аудитов, переборов параметров, пакета агентов и ожидании события в логе. |
| `panel-as-instrument` | Проверить панель оценщиков (слепые читатели, делегированные оценщики, автоматизированные панели) как измерительный прибор — потолок шкалы, разброс строгости, порядок показа, слепота, экологический A/B. Применять при оценке текстов, версий, ответов модели, решений или других результатов панелью читателей или судей в парной или A/B пробе. |
| `proxy-success-check` | Проверка, что успех измерен по самому предмету, а не по доступному признаку, и что правило приёмки не растёт от отказа искать. Применять перед докладом готово или работает по флагу, полю, зелёному тесту, при написании условия приёмки по точности, цене за находку, числу запусков. |
| `report-from-ledger` | Собрать отчёт с числами и находками порождением из одного источника — журнала прогона или файла-статуса, а не пересказом. Применять, когда пишется отчёт об аудите, исследовании или замере, числа уже лежат в артефактах, один итог описывают несколько документов, нужен отчёт для внешнего читателя. |
| `research-implantation-completeness` | Внедрить результаты исследования в рабочую систему (логика, проверки, пороги) полностью и обосновать фолбэк для объектов без калибровки. Применять, когда исследование дало несколько применимых результатов, у части объектов нет своего порога, в докладе звучит «безопасно», новое ядро заменяет старое. |
| `research-report-compliance` | Сверить статистический отчёт исследования с правилами отчётности перед сдачей — N_eff и интервал, поправка на множественность по всему семейству, поток или запас, p перестановок (k+1)/(N+1), статусы утверждений, смещения. Применять при сдаче, аудите, пересмотре отчётов с корреляциями, p-value, метриками-отношениями и другими метриками качества. |
| `research-result-revalidation` | Перепроверить результат исследования перед опорой на него — запустить скрипт, а не читать отчёт, проверить его же кодом, после починки данных статус UNTESTED и пересчёт с блочным бутстрапом. Применять в исследованиях перед ссылкой, внедрением, после пересборки данных. |
| `root-cause-protocol` | Протокол до слов «причина найдена» — контрфактуал вмешательством, два конкурента, механизм, который должен был не допустить сбой, сверка с записями проекта. Применять при разборе сбоя, молчащего скрипта, пропавших данных, эффекта в исследовании, перед докладом «причина в …» или «виноват источник». |
| `run-evidence-file` | Сохранить вывод прогона так, чтобы он остался свидетельством, — отдельный неизменяемый файл на каждый прогон с меткой, шапкой и полным выводом при красном исходе. Применять, когда прогон тестов, проверок допуска, калибровки или замера пишет итог в файл, на который потом сошлётся доклад; когда повторный прогон пишет в тот же файл; когда по пустому stderr или по отсутствию строки в выводе делается вывод о причине. |
| `safe-code-change` | Менять и удалять живой код с доказательством, что поведение не изменилось — копия в backups, чтение всего диапазона, дословный эталон из diff, рантайм и хэш вывода. Применять при рефакторинге, выносе функции, удалении мёртвого кода, заявлении «поведение не изменилось». |
| `series-finding-controls` | Отделить настоящую находку во временном ряде от порождённой спектром или обработкой — фазовые суррогаты, форма Слепяна, линейный бюджет экстремумов. Применять, когда в ряде данных найдены цикл, период, резонанс, значимые пики, паттерн-предвестник перед событием или метрика-предиктор риска. |
| `shared-file-writers-and-locks` | Диагностика общего файла, который пишут несколько процессов, и замка flock, переставшего защищать — поиск всех писателей по имени файла, сверка inode замка. Применять, когда подозревают гонку или порчу архива или журнала, работают два экземпляра долгоживущего процесса, чинят или добавляют блокировку. |
| `silent-failure-diagnosis` | Поиск тихого отказа в живой системе — статус OK и файл на месте, а слой, загрузчик или журнал давно не работает; сторож здоровья слоя. Применять, когда данные не обновляются при зелёном статусе, вину приписывают источнику, пишут проверку здоровья или новый чек. |
| `skill-visibility-check` | Проверить, что навык Claude Code виден в сессиях из разных папок и открывается по своей задаче. Применять после добавления или правки навыка в папке навыков, при настройке ~/.claude/skills или .claude/skills, на вопросы «видит ли Claude навык», «почему навык не срабатывает», «в каких папках доступен навык». |
| `small-sample-number-refusal` | Не выдавать долю или вероятность по малому числу наблюдений — интервал Уилсона всегда, точка ниже выведенного порога скрыта, порог покрытия по односторонней границе. Применять, когда доля, частота успеха, покрытие или вероятность считаются по нескольким прогонам в накопителе, проверке, отчёте. |
| `surviving-mutant-diagnosis` | Разобрать выжившего мутанта до правки — мёртвый код, эквивалентная мутация, слепой тест или более ранняя проверка, заслоняющая свойство. Применять, когда мутационный прогон показал выжившего мутанта, хотя тест на это свойство есть и зелёный. |
| `test-isolation-from-live-state` | Изолировать тест или проверочный скрипт от рабочих журналов и файлов состояния и сверить их до и после прогона. Применять, когда тест зовёт функцию, пишущую файлы, журналы, базы или внешние сервисы, подменяет HOME, пути или окружение, или в рабочем журнале нашлись синтетические записи. |
| `test-proves-property` | Проверить, что тест или сторож доказывает заявленное свойство, а не зеленеет по другой причине. Применять, когда пишется тест, property-тест, сторож или проверка отказа, перед словами тесты проходят или пункт закрыт, при разборе ложнозелёного теста. |
| `threshold-from-method` | Вывести число для приёмки или остановки (порог «выполнено», допустимый остаток, предел ложных, число наблюдений) из метода, установленного для этого вида величины, и уже принятых правил работы, а не спрашивать его у человека. Применять, когда для конца работы, остановки цикла, приёмки прибора или критерия «готово» нужно число и хочется спросить «какое число взять?». |
| `unexplained-red-run` | Сделать непонятный красный прогон расследуемым — сохранять полный вывод упавшего шага проверки на диск и проверить это диверсией. Применять, когда проверка или CI покраснели один раз, а повторы зелёные, тест нестабилен, падение не воспроизводится и вывод не сохранён. |
| `vendoring-outward-paths` | Проверить пути наружу после копирования или переноса модулей — поиск корня по признаку, реальный доступ к ресурсу, одна копия правила пути. Применять при вендоринге, переносе каталога, смене глубины дерева или порядка разрешения модулей (sys.path и аналоги), когда после переноса не находится ключ, конфиг или каталог. |
| `work-scope-guard` | Не придумывать работу, которой не просили, — перед каждым новым куском работы назвать пункт задачи или плана, который он закрывает. Применять в многошаговой работе по плану или списку пунктов, перед тем как начать новый модуль, проверку, свойство, «улучшение для точности», вопрос с вариантами; когда результат, от которого кусок зависит, ещё не известен. |
<!-- /skills-table ru -->

## Skill hints

**Off by default.** Turn on with `GUARDED_AUTO_SKILLS_HINTS=on`. While it is off, the hint call ends before any Python
is started.

When it is on, on every prompt the hint hook compares the prompt with each skill's description and its "When to use"
and "When not to use" sections (`SKILL.md`, or `SKILL.ru.md` for a Russian prompt) and adds one line such as
*Skills that may fit this prompt (keyword match …): guarded-auto-skills:live-archive-repair.* to the session's context. It
matches word pieces, without a model and without network; at most three skills, best first. Prompts shorter than 12
characters (not counting spaces) get no hint; only the first 4000 characters are read.

**It gives hints that do not fit.** Measured on two fixed sets of everyday test prompts that ship with the tests:

| set | prompts with any hint, EN | RU |
|---|---|---|
| everyday hint prompts, 40 (never tuned on) | 9/20 | 3/20 |
| everyday hint prompts of the reminder set, 30 (never tuned on) | 4/15 | 0/15 |

**False hints on everyday prompts:** on the 40 everyday hint prompts (everyday topics: a recipe, a
shopping list, history, travel; `tests/data/hints_everyday_heldout.json`), 12 of 40 (30%) got a
hint although none is about the work the skills cover; of the 30 everyday hint prompts of the reminder set
(`tests/data/heldout_reminders_and_hints.json`), 4 got a hint.

A prompt about something else that shares a word with a skill (a marathon long run, a judging panel in sport, a car
inspection report, fog and visibility, flu isolation) can still name that skill. A prompt about a skill's own work
can get no hint: its word pieces overlap the skill's text too little for the threshold. Treat a hint as a pointer to
check, not as a decision. The time it adds is measured under *What it writes*.

Nothing about the prompt is stored by the hint hook — no text, no hash, no length. If it fails internally it appends
one line to `skill_hint_diagnostics.jsonl` (time, error type, function name).

## Detection report

Type `/guarded-auto-skills:detection-report` in a session. Claude Code runs the plugin's read-only report and tells you what
it found; the report itself calls no model and sends nothing anywhere. The skill grants no tool permission of its own; the
report command follows Claude Code's ordinary permission rules and may require your approval.

- **Reads:** only the plugin's own data directory — the guard's log of blocked commands and reminders, its
  launcher-failure log and diagnostics, and whether an interpreter is pinned. A log that is a symbolic link
  resolving outside that directory is not read, and a `reports/` link pointing outside it is refused (hard links
  are not detected).
- **Does not read your project.** The report shows only what the guard refused; it does not look at your code,
  history, notes or session transcripts. Those sources are shown as unknown.
- **Python:** the report starts through the plugin's launcher with the same choice as the hooks (Python 3.11 or
  newer, found the same way), so the macOS `python3` stub that asks to install developer tools is not started under
  its own name or through a link to it; a copy or a hard link of it named `python3.N` is started once, fails the check
  and is not used again.
- **Writes:** one new file, `reports/detection-report-<UTC time>.json`, in the plugin's data directory (never
  overwriting an earlier one). Ask for the report "without saving" and it is printed instead.
- **Contents:** one list of *probable errors* — one row per guard rule that blocked (or, in shadow mode, warned
  about) a command, with counts, distinct sessions and first/last date. Every row records where it came from (no
  text), which detector produced it and its version, the file's SHA-256, and `uncertainty: unknown /
  NOT_CALIBRATED`: how often a row is right has not been measured, so treat rows as candidates to review.
  Guard health (launcher failures by kind, diagnostics by kind) and reminders by kind are shown as context.
- **Unknown is never 0.** A source that cannot be read here is listed as `unknown` with a kind and a reason
  (for example `UNAVAILABLE / FILE_ABSENT` before the guard has logged anything, `NOT_PROVIDED / NO_DATA_DIR`
  without a data directory). While the guard's log is unknown, the list's `total` is `null`.
- **Privacy:** only values from a fixed list, hashes, counts and dates are copied; anything else in the logs is
  dropped and its field name listed in `rejected_fields`. No path is written into the report.
- **Known limits:** a refusal row with an empty rule list (`rules: []`) is not counted, and the queue still says
  complete; a session id holding U+2028 or U+0085 splits its log line, and the queue says incomplete.

**File handling:** the report protects your own data directory from accidents — stale links, wrong paths — not from
a hostile process changing directories inside that data directory while the report runs. Links are resolved and
checked before reading or writing, and the report file itself is created with `O_NOFOLLOW`; a parent directory
replaced between that check and the write is not defended against (see *What this guard does not protect against*).

## What happens when a command is blocked

Claude Code receives a refusal such as `[Guarded Auto Skills] blocked by rule git-reset-hard. Use a reversible way
(skill guarded-auto-skills:guard-blocked-command); …` and is expected to reach the same goal a reversible way
(the `guard-blocked-command` skill describes how).
If the operation is really intended, run it yourself in a terminal, or switch the guard to warnings
only for that session (see *Configure*).

## What it does not catch

The guard is a safety net, not a security boundary. Each form below is listed in
`tests/data/guard_catalog.json` with its reason; the tests check that it still passes, so if one starts being
caught, the test fails and this list is updated.

- Git commands whose earlier state git keeps: `branch -f`, `checkout -B`, `switch -C`, `update-ref <ref> <new>`
  (the branch reflog keeps the old position); `commit --amend`, `rebase`, `history`, `replay`, `filter-branch` (the
  reflog and `refs/original` keep the old commits); `reset --merge` (staged content stays as an object until gc);
  `reset --keep` (git refuses when a file it would change has local changes);
  `notes` remove and `replace -d`; `gc --aggressive` and `maintenance` with git's default expiry periods for
  unreachable objects and reflog; `worktree prune` (bookkeeping of folders already gone);
  `sparse-checkout` (git keeps modified files).
- `merge`, `rebase`, `am`, `cherry-pick` `--abort`: refusing them would block the way out of a failed operation.
- Remote-tracking branches: `fetch --prune`, `fetch --force`, `pull --force`, `remote remove`, `remote prune` (copies
  of the remote, fetched again).
- Code outside the command text: hooks under `core.hooksPath` or `.git/hooks`, a script file
  (`python3 cleanup.py`, `sh cleanup.sh`, `source cleanup.sh`), aliases and functions from your shell profile, content
  piped into a shell from the network, a file or another program (`curl … | sh`, `cat run.sh | sh`, `jq … | sh`,
  `echo … | base64 -d | sh`), `help.autocorrect` running a misspelt git command.
- Anything known only when the command runs: variables set outside the command (from the environment or the shell
  profile, such as `$PYTHON -c …`), `git --config-env=…`, the output of programs other than a literal `echo` or
  `printf`, values the shell computes while it runs (`printf -v X …`, `read X <<< …`, `${!X}`, `${X%x}`, `${X,,}`,
  zsh `${X:l}`, a word glued from a variable such as `--h${X}ard`), and names built at run time
  (`getattr(os, 're'+'move')`; a name written as one literal, `getattr(os, 'remove')` or `os.__dict__['remove']`, is
  read). The guard fills in only what is written in the command itself. A program copied or linked under another
  name outside the command is read under its new name.
- Programs with their own way to run commands or code that are not named under *Where the guard reads a command* and
  in the `interpreter-inline-delete` row: for example Elixir, Erlang, Guile, Racket, SBCL, CLISP, Groovy, `jshell`,
  `gforth`, OCaml, `ed` with `!…`, a makefile on disk or given to `make` through a here-string or a pipe, `npx rimraf`,
  git's `ext::` transport and
  `rebase.instructionFormat`. Code and commands of the programs named there are read; any other program is read
  only as a program name with arguments.
- External programs: `git lfs prune`, `git filter-repo`, cloud and database tools, `dd`, `mkfs` (see below).
- Commands on another machine: `ssh host '…'`.
- `rm -r` of a single folder under your home or the project (`rm -rf ~/.config`, `rm -rf ./node_modules`): the normal
  use of `rm -r`; only the home folder itself, its parents, the working folder, `.git` and system folders are protected.
- `rm -r` that names every entry of the working folder one by one (`rm -rf src docs a.txt …`): each target is a
  single file or folder.
- `rm` without `-r` of files, also through `xargs` when the list comes from a file, from `cat` or from `printf` /
  `echo` (`rm -f *.log`, `xargs rm -f < files.txt`, `xargs -a files.txt rm -f`, `cat files.txt | xargs rm -f`): a
  delete of named files; with a list from one of the listing programs of the `find-exec-delete` row it is refused.
- `rmdir`, `unlink` and `shred -u` of a named path (`rmdir .git`, `unlink .git`, `shred -u .git/index`), like `rm`
  without `-r`: a delete of named files; `rmdir` refuses a folder that is not empty.
- Interpreter code in a spelling not listed under *Interpreter code the guard reads*
  (`File.public_method(:delete)`, `os.__getattribute__('remove')`), and PowerShell `-EncodedCommand` or `-File`
  with a script file: the code is encoded, in a file or not in a listed form. In the same way: Ruby
  `FileUtils.method(:safe_unlink)`; PHP `'unlink'` given to `array_filter` or `array_walk`
  (`array_filter(glob('*'), 'unlink')`, `array_walk($a, 'unlink')`); PowerShell delete commands inside
  `Invoke-Expression` or `iex` (`pwsh -c "iex 'Remove-Item a.txt'"`).
- Inside nested code (`bash -c`, `sh -c`, `zsh -c`, `eval`, `$( … )`, backticks, process substitution, the run calls
  of interpreter code), the checks that need the working folder: `bash -c 'git checkout a.txt'`,
  `sh -c 'git checkout HEAD a.txt'`, `zsh -c 'git checkout --ours a.txt'`, `eval 'git mv -f a.txt b.txt'` when the
  files exist. Forms that need no folder are refused there too (`bash -c 'git checkout -- a.txt'`).
- `git mv -f` onto an existing file followed by a here-string: `git mv -f a.txt b.txt <<< x`.
- `flock` with the lock file before `-c` or `--command`: `flock /tmp/l -c 'git reset --hard'`; `flock -c '…' /tmp/l`
  is refused.
- `find … -exec git rm` without `-f` or `-r`: `find . -exec git rm {} +` (git itself refuses to remove a file with
  changes).
- A delete of a single folder in backticks, `qx(…)`, `%x(…)` or before awk `| getline`: `ruby -e '`rm -rf build`'`
  (read as a command line, like `rm -rf build` itself).
- `git checkout file.txt` when the event names no working folder, or one that does not exist: an argument counts as a
  path only if it exists in the working folder.
- Overwriting by redirection (`> file`, `>| file`), `truncate`, and an ordinary write, rename or move in a command or a
  program (`open('a.txt', 'w')`, `os.rename`, `mv`, moving to the Trash).

## Known false stops

These safe commands are refused; each is a cost of a rule above, not a separate rule:

- A here-string after `git checkout` is read as a path: `git checkout -- <<< x`, `git checkout <<< a.txt`
  (`git-checkout-discard`).
- `git repack --cruft` with a here-string or with `-d` without `-a`: `git repack --cruft <<< x`,
  `git repack --cruft -d` (`git-objects-prune`).
- An assignment, or `export`, `declare`, `local`, `readonly`, `typeset`, whose value is `rm -rf ~`: `X='rm -rf ~'`,
  `export X='rm -rf ~'` (`rm-recursive-broad-target`).
- `find` with `-name` or `-path` whose pattern holds `rm` with options: `find . -path '*rm -rf*' -print`,
  `find . -name '*rm -rf*' -print` (`rm-recursive-unparsed-target`); a pattern without options
  (`find . -name rm -print`) passes.
- `wget -U=…` written with `=`: `wget -U='rm -rf ~' URL` (`rm-recursive-broad-target`); with a separate value
  (`wget -U 'rm -rf ~' URL`) it passes.

## What this guard does not protect against

**Threat model:** guarded-auto-skills protects against *accidental* destructive commands issued through Claude Code's
Bash tool on a machine whose files, `PATH` and Python you control; it is not a defence against someone who
deliberately tries to get around it.

Outside that model it does not help:

- **A deliberately faked interpreter.** The interpreter check (a one-time computed answer, an acknowledgement
  from the hook run) catches broken or stub interpreters, not a program written to imitate it: anyone who can
  put an executable on `PATH`, edit the recorded interpreter (`hook_python`) or set `GUARDED_AUTO_SKILLS_PYTHON` can
  also replace Python itself, and such a program can print the expected answers without running the guard.
- **Anyone who can change the plugin or its settings** — edit the plugin files, its data directory, or set
  `GUARDED_AUTO_SKILLS_MODE=off`/`shadow` in the environment Claude Code starts from.
- **Intentional evasion** of the command check, for example the forms listed in *What it does not catch*, or
  any other wording built to avoid the rules.
- **Dangerous text that is data, not a command.** `cat <<<'rm -rf /'`, `echo "rm -rf ~"`,
  `tee notes.md <<<'rm -rf ~ is dangerous'`, a commit message, an issue body (`gh issue create --body '…'`) or a
  comment containing a destructive command are not refused: the guard reads what would execute, and such text is
  only printed or stored. The exceptions are listed under *Known false stops*.
- **Destructive commands outside the `rm` and `git` rules:** cloud and database tools (`aws s3 rb --force`,
  `gcloud … delete`, `DROP DATABASE`), disk and permission tools (`dd`, `mkfs`, `chmod -R 777 /`), and
  package-manager wrappers (`npm exec -- rimraf ~/*`). There is no rule for them in this version.
- **A folder under your home named in full** (`rm -rf ~/.config`, `rm -rf ~/{Documents,.config}`): only the home
  folder itself, the working folder, its parents, `.git` and system folders are protected. A wildcard directly in your
  home folder (`rm -rf ~/D*`) is refused, and so is a path that resolves to a protected folder through a link
  (`rm -rf link/..`, or `rm -rf link` where `link` points to your home folder): paths are resolved on this disk
  before the check.
- **Encoded payloads** (`base64 -d | sh`, `python -c` with a built string): the guard does not decode or evaluate;
  apart from the literal values listed under *Where the guard reads a command*, it reads the command text as written.
- **Deleting all of `/tmp`** and the other temporary roots: allowed by design, they are not protected targets;
  `rm -rf /tmp/*` is refused only when the working folder is under `/tmp` (then the pattern reaches it).
- **Anything that is not a Bash tool call:** commands you run yourself in a terminal, file changes made by
  Claude Code's Write/Edit tools, MCP servers and other tools.
- **Execution itself.** The guard reads the command text before it runs and can refuse it; it does not
  sandbox, limit or watch the process once a command is allowed.
- **Sessions where the guard is not running** — no working Python 3.11+, plugin disabled, or a hook that
  Claude Code could not start. Without Python you are told on every call; if Claude Code cannot start the
  hook at all (for example a plugin path containing `"`, `$` or a backtick), there is no message.
- **Hard links, a replaced parent directory, and anything not in the list below.** The plugin's promise about
  writing is narrow — see *Where it writes* under *What it writes*. It does not detect hard links, does not defend
  against a process that replaces a directory inside the data directory while the plugin runs, and makes no promise
  for places not in that list.

## Configure

Set these in the environment Claude Code starts from (values in any letter case; for `GUARDED_AUTO_SKILLS_MODE`
and `GUARDED_AUTO_SKILLS_SKILL_LIST` spaces around the value are ignored):

| Variable | Effect |
|---|---|
| `GUARDED_AUTO_SKILLS_MODE=shadow` | do not block; show the same message as a warning |
| `GUARDED_AUTO_SKILLS_MODE=off` | all hooks do nothing: the launcher ends before starting Python and writes nothing, not even the data directory |
| `GUARDED_AUTO_SKILLS_PYTHON=/path/to/python3` | interpreter for the hooks (otherwise see below) |
| `GUARDED_AUTO_SKILLS_DISABLED_CONTROLS=CTL-001,…` | turn off individual prompt reminders by id (see *Reminders against mistakes*), or the repeat rule by its name `sandbox-apply-exit-71-repeat`; ids and names in any letter case |
| `GUARDED_AUTO_SKILLS_HINTS=on` | turn on skill hints (off by default; see *Skill hints*) |
| `GUARDED_AUTO_SKILLS_SKILL_LIST=off` | do not add the skill list at session start (on by default; see *Skills*) |

**Interpreter.** On first run the hook picks the newest `python3.N` (N ≥ 11) on `PATH` that passes a
check — it must compute a one-time value and report Python 3.11 or newer; an exit code alone does not count —
(otherwise `python3`, under the same check), and records its name (`python3.N` or `python3`, never a path)
in the plugin's data directory (`hook_python`); later runs look that name up on `PATH`. On macOS, `/usr/bin/python3` is never
started when the command line developer tools are not installed (`xcode-select -p` fails): there it is a stub
that opens a dialog asking to install them. Later runs reuse it, which avoids a slow `python3` shim.
Every run of the hook must also return an acknowledgement carrying that value and an answer in the hook
protocol. If the recorded interpreter stops working (removed, broken, a version-manager shim without that
version, a stub that exits 0 and does nothing), the same call records the failure, chooses again, still applies
the guard, and shows a one-line notice. If Python works but the guard itself does not answer correctly, every
call shows the *"NOT protecting"* message. For the hint hook the same problems show *"guarded-auto-skills skill
hints are off: …"* instead; the guard reports its own state from its own call.
A broken `GUARDED_AUTO_SKILLS_PYTHON` is reported the same way and an automatically chosen Python is used instead.
Delete `hook_python` to choose again after installing a newer Python.

The hook runs in Python's isolated mode without the `site` module (`-I -S`): `PYTHON*` variables, site
packages, the user site directory and the current directory do not affect it, and a stray file next to the hook cannot replace a standard-library
module.

## What it writes

Everything goes to the plugin's data directory, `~/.claude/plugins/data/<plugin-id>/` (Claude Code
provides it as `CLAUDE_PLUGIN_DATA`; it is kept across plugin updates and, by default, deleted when
the plugin is uninstalled from its last scope). If a hook is started without `CLAUDE_PLUGIN_DATA`
(for example when the launcher is run by hand), the same files go to `$XDG_STATE_HOME/guarded-auto-skills/`,
or `~/.local/state/guarded-auto-skills/` when `XDG_STATE_HOME` is unset; that folder is not removed on
uninstall. Files are created with owner-only permissions. Nothing is written into the plugin folder or
your project.

| File | One line per | Contains |
|---|---|---|
| `guard_hooks.jsonl` | blocked command or added reminder | time, event, decision, rule names, control ids, **length of the input** (no hash of it), latency, session id as Claude Code sends it (not hashed: the detection report counts distinct sessions by it), tool name, names of the event's top-level fields (no values) |
| `guard_observations.jsonl` | same, one line per control | the same fields in a per-control form, with an HMAC-SHA256 of the input keyed with `install_key` in place of a plain hash; session id not hashed |
| `guard_observations.jsonl.index.sqlite3`, `.lock` | — | duplicate-suppression index of the observations file (ids and hashes only) and its lock |
| `guard_diagnostics.jsonl` | internal hook failure | error type, the module of the error class, the hook function and line where it failed, Python version; no input, no paths |
| `skill_hint_diagnostics.jsonl` | internal skill-hint failure | time, error type, function name; no input |
| `launcher_failures.jsonl` | interpreter problem | time, hook file name (`guard_hook.py` or `skill_hint.py`), kind (`no_working_python`, `pin_failed`, `explicit_failed`, `chosen_failed`, `plugin_files_missing`, `emit_merge_failed`), where the interpreter came from, its exit code; no paths, no input |
| `guard_refusals.jsonl` | sandbox refusal before the payload | time, HMAC-SHA256 (keyed with `install_key`) and length of the command and of its result, HMAC-SHA256 of the session id and of the tool call id, status; no text, no paths, nothing about the working folder or the permission mode (here the session id is hashed because the row is matched by hashes only: the session and the command) |
| `hook_python` | — | name of the pinned interpreter (`python3.N` or `python3`; no path) |
| `install_key` | first record that needs a keyed hash | 32 random bytes as hex, mode 0600, created once and never written again: it is written to a temporary file and linked into place, so a hook that starts at the same moment reads the same key; the key of the HMAC values above; always in the data directory |

No file name and no file in the data directory holds an absolute path or your user name. No bytecode cache is
written (the hooks run with `python -B`: a cache would repeat the plugin's installation path), and the interpreter pin
is a name, not a path. Checked by a test: the plugin installed under a folder named like a user, with `HOME`, `TMPDIR`,
the working folder and a Python under that folder; after every event, a broken and a missing Python and the detection
report, no name and no file in the data directory holds that name or the temporary root.

Without the bytecode cache a hook call starts a little slower. Median time of one call through the launcher, as the
whole process started by Claude Code (`sh run_guard.sh` with one event on stdin, wall-clock time from start to exit),
measured on one machine: the guard takes 50–71 ms and the skill hint 42–50 ms depending on the Python
version and the run (several runs of 22 calls each); the
skill list at session start 6 ms (no Python).

The text of prompts and commands is **not** stored, and neither is a plain hash of it: the decision log keeps the
length only, and the observation and refusal records keep HMAC-SHA256 values keyed with `install_key`, a random key
created in the data directory on the first such record. Without the key a guessed input cannot be checked against
these values. Whoever holds the data directory together with `install_key` can still check a guess (compute the
HMAC of a guessed command and compare), so treat the data directory as private. Allowed commands that match no rule
are not logged at all.

If a file in the data directory cannot be written — the folder is missing and cannot be created, it is
read-only, a sandbox denies the write, or the name is a link (see below) — the guard's decision does not change:
a blocked command stays blocked and an allowed one stays allowed. The call then shows one message, for example
*"Guarded Auto Skills: cannot write its logs in &lt;data directory&gt; (EPERM); protection is still active, logging is
off."*, with the error code of each failed write; nothing else is printed.

What counts as a failed write, each case covered by a test:

- opening or creating a file, or creating a folder, in the data directory;
- on a file the hooks open for writing there: `write` (including a short write, shown as `SHORT_WRITE`),
  `writelines`, `flush`, `fsync`, `close`;
- on a descriptor the hooks open there with `os.open`: `os.write` (including a short write), `os.fsync`, `os.close`;
  A `SHORT_WRITE` notification from the skill-hint diagnostic loader does not block prompt processing.
- the launcher's own writes: the interpreter pin, `launcher_failures.jsonl`, `guard_diagnostics.jsonl`.

The tests cause these failures with a missing folder that cannot be created, a read-only folder, a sandbox denial,
a link, a directory in the file's place, and errors injected after the file was opened (`EIO`, `ENOSPC`, a short
write). The shipped hooks never call `fsync` or `writelines`; those two are tested with a stub hook. Not covered:
SQLite's own writes of `guard_observations.jsonl.index.sqlite3` and its `-journal`, which the SQLite library makes
without Python file objects. When the index fails, the observation line is still appended through a watched file.

The message is joined to the hook's answer as `systemMessage` without a second interpreter. If an answer already
has its own `systemMessage` (the shipped hooks never write one) and joining the two fails, the answer goes out
unchanged and `emit_merge_failed` is recorded in `launcher_failures.jsonl`.

Not verified: that Claude Code shows this `systemMessage` together with a blocking decision. The tests check the
hook's output, not what Claude Code displays.

### Where it writes

**Promise:** the plugin does not write outside its data directory **through a symbolic link** at any of these
places:

- the guard's logs: `guard_hooks.jsonl`, `guard_diagnostics.jsonl`, `guard_observations.jsonl` and
  its `.lock`, `.index.sqlite3` and sqlite's `-journal`; the launcher's `launcher_failures.jsonl`;
- the skill hint's `skill_hint_diagnostics.jsonl` (the final file name is opened without following a link);
- the temporary file of the interpreter pin `hook_python`;
- the detection report's `reports/` folder and report files.

What happens when one of these names is a symbolic link — nothing is written through it in any case. Where a log
line or the pin is not written, the call shows the message described above (error code `ELOOP` for a link,
`EEXIST` for the temporary pin file):

- `guard_hooks.jsonl`, `guard_observations.jsonl` and its `.lock`: the write is skipped and a line
  without a path is added to `guard_diagnostics.jsonl` (`hook_telemetry_error` or `observation_adapter_error`);
- `launcher_failures.jsonl`: the line is not written; `launcher_log_is_link` is added to the diagnostics;
- `guard_diagnostics.jsonl` itself: the diagnostic line is dropped (there is nowhere safe to note it);
- `skill_hint_diagnostics.jsonl`: the diagnostic line is dropped; a failure to record it does not block the prompt;
- the temporary file of `hook_python`: the pin is not updated on that call;
- `.index.sqlite3` and sqlite's `-journal`: the observations log is still appended, without its index (the
  adapter removes the link or the unusable index and rebuilds later); nothing is noted;
- `reports/` (a link leading outside, or not a directory): the report refuses with a message on stderr and exit
  code 1, nothing is written; nothing is noted;
- a report file name that already exists (a link included): the next free name with a numeric suffix is used.

Each place is tested with a link at that name; for some places the diagnostic line itself is checked by reading the
code, not by a test. `hook_python` itself is replaced as a whole by rename (a link there is replaced, not written
through); that is checked by reading the code, not by a test.

**Not promised:** hard links; a directory inside the data directory being replaced while the plugin runs; the
bytecode cache that Python itself may keep next to its own library
when the launcher checks an interpreter or when the detection report starts (the report is not run with `-B`, and
it turns bytecode writing off only after its standard-library imports); the data directory path itself (it is
given by Claude Code).

## Disable or remove

```bash
claude plugin disable guarded-auto-skills
claude plugin uninstall guarded-auto-skills
```

`GUARDED_AUTO_SKILLS_MODE=off` switches the hooks off without uninstalling. Skill hints are off unless
`GUARDED_AUTO_SKILLS_HINTS=on` is set.

**Sessions that are already open:** `disable` and `uninstall` take effect in new sessions. A Claude Code session that
was already open can keep running the plugin's hooks until it is restarted, so close or restart your other sessions
before you remove the plugin. After removing, check that `~/.claude/plugins/data/<plugin-id>/` is gone, and delete it
if it came back (*Complete removal*, step 5). Measured with Claude Code 2.1.351: an open session ran the plugin's
prompt hook after `disable` and re-created the data directory after `uninstall`. Claude Code also documents
`/reload-plugins` for applying plugin changes in an open session (*Discover plugins*); whether it stops this plugin's
hooks was not measured.

**What `uninstall` promises:** for new sessions the plugin is deactivated — removed from Claude Code's list of
installed plugins — and its data directory is deleted. A session that was already open can still run the plugin's
hooks and re-create the data directory (see above). It does not promise that every file is gone: see *Complete
removal*.

## Complete removal

1. `claude plugin uninstall guarded-auto-skills` removes the plugin from Claude Code's records (`installed_plugins.json`,
   `enabledPlugins` in settings) and deletes its data directory `~/.claude/plugins/data/<plugin-id>/` (add
   `--keep-data` to keep it).
2. The installed copy stays in Claude Code's plugin cache,
   `~/.claude/plugins/cache/guarded-auto-skills/guarded-auto-skills/<version>/`, with an `.orphaned_at` marker in it.
   Claude Code's background cleanup deletes such a copy once the marker is at least 14 days old and no session on
   the machine still uses it. The cleanup runs only while at least one plugin is installed: after you uninstall
   your last plugin, the copy stays until you install another (Claude Code documentation, *Plugins → Cleanup of
   previous versions*). This is how Claude Code handles every plugin, not something guarded-auto-skills does: a minimal
   unrelated plugin keeps its copy the same way.
3. To remove the copy now, delete the folder. To remove it by hand:

```bash
rm -r ~/.claude/plugins/cache/guarded-auto-skills/guarded-auto-skills
```

4. `claude plugin marketplace remove guarded-auto-skills` removes the marketplace too (and uninstalls the
   plugin if it is still installed). Measured with Claude Code 2.1.351: it does not delete the cached copy, so run
   the command in step 3 as well.
5. `disable` and `uninstall` take effect in new sessions. A Claude Code session that was already open can keep
   running the plugin's hooks until it is restarted, and so can re-create the data directory after `uninstall`
   (measured with Claude Code 2.1.351). Close or restart your other sessions before step 1. After removing, check
   that the data directory is gone, and delete it if it came back:

```bash
ls ~/.claude/plugins/data/ | grep guarded-auto-skills
rm -r ~/.claude/plugins/data/guarded-auto-skills-guarded-auto-skills
```

## Полное удаление

1. `claude plugin uninstall guarded-auto-skills` убирает плагин из учёта Claude Code (`installed_plugins.json`,
   `enabledPlugins` в настройках) и удаляет его каталог данных `~/.claude/plugins/data/<plugin-id>/` (`--keep-data`
   его сохраняет).
2. Установленная копия остаётся в кэше плагинов Claude Code,
   `~/.claude/plugins/cache/guarded-auto-skills/guarded-auto-skills/<version>/`, с маркером `.orphaned_at` внутри.
   Фоновая очистка Claude Code удаляет такую копию, когда маркеру исполнилось 14 дней и ни одна сессия на этой
   машине её не использует. Очистка работает, только пока установлен хотя бы один плагин: после удаления последнего
   плагина копия остаётся до установки следующего (документация Claude Code, *Plugins → Cleanup of previous
   versions*). Так Claude Code обращается с любым плагином, не только со guarded-auto-skills: минимальный посторонний
   плагин оставляет копию так же.
3. Чтобы убрать копию сразу, удалите каталог:

```bash
rm -r ~/.claude/plugins/cache/guarded-auto-skills/guarded-auto-skills
```

4. `claude plugin marketplace remove guarded-auto-skills` убирает и сам каталог плагинов (и удаляет плагин,
   если он ещё установлен). Замер на Claude Code 2.1.351: копию в кэше эта команда не удаляет, поэтому выполните и
   команду из пункта 3.
5. `disable` и `uninstall` действуют на новые сессии. Уже открытая сессия Claude Code может выполнять хуки плагина,
   пока её не перезапустить, и поэтому может заново создать каталог данных после `uninstall` (замер на Claude Code
   2.1.351: открытая сессия выполнила хук запроса после `disable` и заново создала каталог данных после
   `uninstall`). Перед пунктом 1 закройте или перезапустите другие сессии. После удаления проверьте, что каталога
   данных нет, и удалите его, если он вернулся:

```bash
ls ~/.claude/plugins/data/ | grep guarded-auto-skills
rm -r ~/.claude/plugins/data/guarded-auto-skills-guarded-auto-skills
```

   Для применения изменений плагинов в открытой сессии Claude Code документирует `/reload-plugins` (*Discover
   plugins*); останавливает ли она хуки этого плагина, не замерялось.

## Tests

```bash
cd guarded-auto-skills && python3.11 -B -m unittest discover -s tests -v
```

Use Python 3.11 or newer (`python3.11`, `python3.12`, `python3.13`, `python3.14`); a bare `python3` may be an older one.

The tests run the hook exactly as Claude Code does (JSON on stdin) against a fixed set of 46
destructive commands (all must be denied), 32 safe look-alikes (none may be denied) and the 6
uncaught forms above, plus every example of the catalogue `tests/data/guard_catalog.json` and the command inputs
of four regression sets (962 in `tests/data/review_cases_a.json`, 2175 in `tests/data/review_cases_b.json`,
1957 in `tests/data/review_cases_c.json` and 5110 in `tests/data/review_cases_d.json`, each on a disposable project rebuilt by
`tests/review_runner.py`), and run the skill-hint hook through the same launcher (scoring checked by
hand on made-up skills, the "When not to use" veto, the threshold boundary, Russian files, switching off,
no prompt in the data directory, failures visible). They write only to a temporary directory. They never start
the macOS system `python3`: stubs stand before it on every child's PATH, and a test fails if one is called
(`tests/_no_system_python.py`).

## License

Apache License 2.0 — see `LICENSE`; copyright notice in `NOTICE`. Contributions are accepted under the same
license with a Developer Certificate of Origin sign-off; contributors keep the copyright of their parts (see
`CONTRIBUTING.md` and `CONTRIBUTORS.md`).

The *Sponsor* button of the repository (`.github/FUNDING.yml`) works only after GitHub Sponsors is enabled for
the owner's account.

## Лицензия

Apache License 2.0 — текст в `LICENSE`, уведомление об авторском праве в `NOTICE`. Вклад принимается под той же
лицензией с подписью Developer Certificate of Origin; авторское право на свои части остаётся за участниками (см.
`CONTRIBUTING.md` и `CONTRIBUTORS.md`).

Кнопка *Sponsor* репозитория (`.github/FUNDING.yml`) заработает только после подключения GitHub Sponsors к учётной
записи владельца.
