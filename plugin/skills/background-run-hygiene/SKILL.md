---
name: background-run-hygiene
description: Launch a long run in the background, collect its outcome and leave no hanging processes — no home-made wait loops, no exit code lost in a pipeline, cleanup after a process is killed. Use when starting CI, a full regression suite, a sweep or a long audit, on questions like "is the run going?", "how much is left", "what is in the background", and after pkill or an interrupted run.
---

# Background run hygiene

**When to use:** a run longer than a few minutes is being started (full regression suite, sweep,
audit, batch of agents), or you need to know what is left in the background, or a hung process
has just been killed.
Typical requests: my wait loop never ends; pgrep keeps matching its own command; is the job stuck or still alive; piping through tail hid the failure; kill the stale process; which session owns this PID; nohup job died with no output; orphaned processes left after the suite

**When not to use:** a run that finishes in seconds within the same turn; a question about the meaning of a result already obtained — that is analysis of a number, not management of a run.

**Steps:**

1. **Launch in the background with the agent harness's own background-task mechanism** (in Claude
   Code — run the Bash tool in background), not `nohup … &` inside the command: the wrapper exits
   at once, and the process loses its output and dies on SIGHUP. The result arrives as a task
   completion notification, and the path to the output file is already in it.
2. **Take the outcome from the task's output file**, not from a separate waiter. A home-made loop
   like `until ! pgrep -f "run_suite.py --full"; do sleep 20; done` hangs forever: `pgrep -f` finds
   ITSELF — the shell's launch line contains the same text. If waiting is truly needed, look the
   process up by PID (`kill -0 "$pid"`), not by a substring of the command.
3. **Do not pipe the measurement through `tail`, `head` or `grep`**: a pipeline's exit code is the
   code of its LAST command, and a red run will look green. Write output to a file
   (`> file 2>&1`), print the exit code separately (`echo "code $?"`), and read the tail from the file.
4. **Do not edit files that the running job reads.** Some test harnesses and pipelines copy sources at the
   start of each case; writing to them mid-run produces a false failure. Collect edits and apply
   them after the completion notification. If the run observes the object as a whole (file
   inventory, process accounting), do not touch the object at all, not even by reading:
   `git status` updates the mtime of the `.git` folder, and the object's name in the text of your
   own command is found by process search. Launch such a run as a separate command without the
   object's name in its text; if the run fails because of such a touch, do not make it pass by editing what the run
   expects — record the cause next to it and repeat the run as a new run under its own name.
5. **Do not kill someone else's process.** The command name does NOT identify the owner: the same
   script name (e.g. `run_suite.py`) can exist in several projects, and `ps` does not show the working
   directory. Before any `kill`, establish the owner:
   - working directory — `lsof -p <pid> -a -d cwd` (or `lsof -p <pid> | grep cwd`);
   - whether it matches the folder of THIS task; if not, the process belongs to someone else —
     do not touch it and tell its owner;
   - stop your own background tasks with the session's own means (by task ID), not with `kill`
     on a PID from the shared list;
   - find the owning SESSION by a feature that exactly one candidate has (its session ID,
     model, working directory — whatever your list of sessions shows), and check that exactly one session in the list
     matches it; a feature several sessions share (the same model or setting) does not identify the owner; if no single match
     is found, ask instead of choosing. Stopping a session's turn does not stop its background agents.
6. **Zero child processes is NOT a sign of a hang.** A batch run starts items one after another,
   and between items there is no child at all; the check "zero children ⇒ hung" kills live work.
   Signs of a real hang: CPU time does not grow between two measurements
   (`ps -p <pid> -o etime=,time=` twice with a pause), the output file does not grow, and the task's
   log has had no new lines for a long time. Resolve doubt in favour of the live process.
7. **Before reporting "nothing is left in the background", show the count:**
   `ps aux | grep -E "<tool names>" | grep -v grep | wc -l` must give 0, every remaining task
   has its status named, and every killed process has its working directory named.

**How to check it worked:** the run's output file and its exit code (not the pipeline's code) are
named; after the run the count of live tool processes is zero; no task is left in the "running"
state with no work; for each killed process its working directory is named — your own; for each
stopped session the feature that matched exactly it is named; while a run that observes an object
was going, no command touched that object.
