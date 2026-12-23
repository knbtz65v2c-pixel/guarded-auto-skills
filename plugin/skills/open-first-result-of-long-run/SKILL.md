---
name: open-first-result-of-long-run
description: Report on the progress of a long background run from an opened result, not from its pace — wait for and open the first unit of output. Use on questions like "is the work going?", "where is the background job now?", "how much is left", when launching audits, sweeps or a batch of agents, and when waiting for an event in a log.
---

# Open the first result of a long run

**When to use:** a long batch run has been launched — an audit across many directories, a sweep, a
batch of agents, a long computation — and a progress report is coming.
Typical requests: is the background job still going; what is the progress of the audit; how long until it finishes; any output yet from the sweep; are the agents done; what percentage is complete; wait until the line appears in the log; did the batch pick up the right folder

**When not to use:** a run that has already finished with the result in hand; a question about the content of the result rather than the progress of the work. Nor jogging, marathon training or other sport.

**Steps:**
1. Wait for the earliest available part of the result that can be opened while the run is still
   going: the first finished unit of output (the first report, the first export file), or, if the
   run produces no finished units until the very end, whatever material about its subject it has
   already produced (an intermediate export, the scope and parameters announced at start, the run's
   record of the accepted task).
2. Open it and check its subject against the task: which scope and target the run actually
   processed (for example, a `Scope:` line at the top of a report), and whether that is the scope
   that was assigned.
3. Remember that a path in a tool's argument is not necessarily its task: for example, a review
   command may review the branch diff rather than the folder passed as an argument.
4. If the subject does not match, report that, not the pace.
5. Do not report "work is going" (minutes, percentages, hours remaining) without an opened result.
6. Do not replace a deliberately frozen source (a copy kept for comparison) with the live one, even
   if it looks outdated: the freeze keeps runs comparable.
7. Wait for a result or an event (a line in a log, an entry in a journal) only with a background
   watcher that sends a notification, and end the turn with the report "watcher set". A blocking
   `sleep` in a turn — tens of seconds at most, and only to check the process right after launch,
   not to wait for an event.

**How to check it worked:** the first progress report names the opened result file and says whether
its subject matched the task.
