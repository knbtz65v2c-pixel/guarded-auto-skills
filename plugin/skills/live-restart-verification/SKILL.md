---
name: live-restart-verification
description: Restart a live process (a long-running process, a service, a background daemon) after a code edit and verify the edit is actually live — the code-version field (e.g., a commit hash) in the state snapshot, a log line, a journal entry, a new field. Use when an edit to the code of a live process or its layers does not reach production without a restart.
---

# Restart a live process after an edit and verify the edit is live

**When to use:** the code of a live process, or of a module it loads (a layer), has changed, and without a restart the
edit will not reach live (the module is cached, the process started before the edit).
Typical requests: restart the daemon so my fix takes effect; the service still runs the old code after the edit; is the patch live yet; reload the worker after deploy; the change does not show up in production; the new field is missing from the state snapshot; did the restart pick up the new commit hash; bounce the service without spawning a duplicate instance

**When not to use:** a script that starts fresh on every call — there is no process cache; the question of
whether the edit itself is correct on the merits.

**Steps:**
1. Check all four conditions:
   1. the edit is part of the current task from the user;
   2. without a restart it does not reach live;
   3. no long run is in progress that a restart would cut off (e.g., a full batch run of the system);
   4. the edit does not change behaviour of the process that its owner decides on, not the person making
      the edit (e.g., business rules, limits, externally visible behaviour).
2. All met — restart it yourself without asking. Condition 3 not met — wait for the run to finish.
   Condition 4 not met — ask the owner: this is a decision about the process's behaviour. Condition 1 not
   met — do not touch the live process on your own initiative and do not hide a restart inside another task.
3. Restart the way this process is normally managed — the same way it was brought up, so that a second
   instance does not appear next to the live one:
   - a supervisor runs the process — hand the restart to the supervisor with its command (systemd:
     `systemctl restart <unit>`, launchd: `launchctl kickstart -k gui/<uid>/<label>`); do not start
     anything by hand next to it;
   - the process was started by hand — the regular start command from the process's directory: the process
     itself, the mode it lives in, the flag that displaces the previous instance, and appending to the log,
     detached from the terminal. For example:
     ```bash
     cd <live process directory> && nohup <start command> <replace-previous flag> >> <log>.log 2>&1 & disown
     ```
     The displacement flag asks the previous process to leave and only then replaces it;
     without it the live process is not touched. If the CLI has no such flag, first stop the previous
     instance, make sure it is gone, and only then start the new one.
4. After the restart, check (for a process without a state snapshot and a production journal — a service
   that answers requests — the snapshot and journal items do not apply: the check is a log line and the
   control request from step 5):
   - the code-version field (e.g., a commit hash or build ID) in the live process's state snapshot is not older than the code version with
     the edit;
   - the log has a line proving that the fixed module ran;
   - the process's own journal of events got the expected entry — exactly one, not zero and not two (if the journal
     writes only on events and the edit does not touch them, the expectation is zero new entries);
   - the new field (if the edit adds one) is actually present in the live process's state snapshot, not
     only in the code.
5. A module status meaning "has not run yet" right after the restart is legitimate; the same status after two of the
   module's scheduled intervals is already a breakage. For a process without periodic modules (a service that answers
   requests), send it a control request after the restart: served — it works; not served — breakage. For a
   process with periodic work but no module statuses — a trace of each period in the log: two intervals
   without a trace — breakage.
6. A check that failed because the running version differed from the code must pass after the restart.

**How to check it worked:** all four items of step 4 are confirmed by reading the snapshot, the log and the
journal after the restart (for a process without a snapshot and journal — by a log line and the answer to
the control request), not inferred from the command having run.
