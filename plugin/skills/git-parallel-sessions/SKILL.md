---
name: git-parallel-sessions
description: Commit in a repository where other sessions work in parallel — right when a patch is ready, only your own files, no git add -A, and what to do when edits disappear. Use on any request to commit (including "save and commit"), and before reset, clean, stash.
---

# Git with parallel sessions

**When to use:** work in a repository or workspace where other sessions may be running (including
nested subfolders with their own repositories); a finished patch; a commit; edits or a commit have
disappeared; `git reset --hard` or `git clean` is needed. The rule itself: commit each finished
atomic patch as soon as its check is green — with several parallel sessions over one repository an
uncommitted edit has no owner, and a neighbouring session wipes it with one command;
`git reset --hard` and `git clean` only on the user's explicit request and only after
`git status`; if work has disappeared, first `git reflog`, then tell the user that a parallel
session is active — redoing the work while the neighbour is active repeats the loss. Below is the
order of actions.
Typical requests: my changes vanished from the working tree; the last commit is gone; someone reset the branch; another session overwrote my edits; stage only my files; recover lost work with reflog; commit the finished fix now; git status shows files that are not mine

**When not to use:** a repository where only one session is known to work and edits are not shared; the question of what exactly to change in the code. Nor rehearsals, lessons, therapy or meetings held at the same time.

**Steps:**
1. Before long work, record the starting point: the state of the working tree and the tip of
   history, if history is not empty (in git — `git status` and `git log -1`); remember the tip's
   identifier, and with empty history — the fact itself that there are no commits yet.
2. A finished atomic patch with a green check — commit at once, do not accumulate until the end of
   the phase.
3. Before committing — `git status --short`; for each line decide: is this the result of my task,
   or service/someone else's.
4. Add only your own files by name: `git add path/file.py path/file.md`. Do not use `git add -A`
   or `git add .`.
5. Service files (harness settings like `.claude/settings.local.json`, caches, local configs) go
   into `.gitignore`, not into the commit.
6. `git reset --hard` and `git clean` — only on the user's explicit request and only after
   `git status`: they wipe other people's work.
7. If something has disappeared or looks odd, open the log of history-tip movements (in git —
   `git reflog`); a reset shows up as an entry moving the tip to the previous commit (in git —
   `reset: moving to HEAD~1`); the lost work is recovered by the entry's identifier — inspect its
   contents and carry it into the current branch (in git — `git show <hash>` /
   `git cherry-pick <hash>`).
8. Do not restore silently: first find out from `reflog` what happened, and tell the user that a
   parallel session is active. Redoing the work while the neighbour is active repeats the loss.

**How to check it worked:** after the commit `git status --short` shows none of my files;
`git show --stat HEAD` contains only the task's files; the hash remembered at the start is in
`git log`, and `git reflog` has no foreign `reset`.
