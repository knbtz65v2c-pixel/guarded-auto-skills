---
name: guard-blocked-command
description: What to do when the guarded-auto-skills hook denies a shell command ("[Guarded Auto Skills] blocked by rule ..."). Use when a Bash call was refused by the guard for git reset --hard, git clean, git checkout of paths, git stash drop/clear, rm -rf of a broad target, find -delete, or inline interpreter code that deletes files. Do not use for ordinary permission prompts, failing tests, or sandbox errors unrelated to the guard.
---

# A command was blocked by the guard

**When to use:** a Bash call was refused by the guard for git reset --hard, git clean, git checkout of paths, git stash drop/clear, rm -rf of a broad target, find -delete, or inline interpreter code that deletes files.
Typical requests: the hook refused my reset; command denied, what now; how do I throw away local changes safely; restore one file to the last commit; remove untracked build artifacts; delete the directory I created; discard all edits without losing work; the guard stopped my cleanup

The guard blocks a narrow set of operations that destroy uncommitted or unrecoverable work.
A block is not an error to work around. It means: the same goal must be reached a reversible way,
or the person must decide.

## Steps

1. **Name the goal, not the command.** Write one line: what state the working tree should be in
   afterwards (for example "file `x.py` back to the committed version", "build outputs removed").
2. **Look before acting.** Run `git status` and `git stash list`; read what the destructive command
   would have removed. If anything there is not yours (another session, another person), stop and
   ask.
3. **Pick the reversible equivalent.**
   - discard edits of one file → copy it aside first, then `git restore -- <file>`;
   - throw away all local changes → `git stash push -u -m "<tag>"` (recoverable), not `reset --hard`;
   - remove untracked files → list them with `git clean -n`, move the ones to delete into a
     dated folder under the system temp directory;
   - drop a stash → leave it; stashes are cheap;
   - delete a directory → delete the exact path you created, never `.`, `~`, `*` or a parent.
4. **If the destructive form is really required**, do not rephrase the command to slip past the
   guard (text run as code, a nested shell, variables, encoded text). Tell the person what will be lost and ask them
   to run it themselves or to set `GUARDED_AUTO_SKILLS_MODE=shadow` for that session.
5. **Record the outcome**: which command was blocked, what was done instead, what was preserved.

## Check

The step is done when `git status` (and `git stash list` if relevant) shows the intended state and
nothing that existed before the block was lost without the person's decision.
