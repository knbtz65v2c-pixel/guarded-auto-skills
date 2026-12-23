---
name: silent-failure-diagnosis
description: Find a silent failure in a live system — status OK and the file in place, while a layer, loader or journal stopped working long ago; a layer health guard. Use when data stops updating under a green status, the blame is put on the source, or a health check or a new check is being written.
---

# Finding a silent failure — "the file is there, the layer is silent"

**When to use:** data, a field or a dashboard row stops updating while the status is green; the cause is
said to be "the source doesn't provide it"; a layer health check, a guard or a new check is being written or
edited; the system is about to start treating some lag as normal.
Typical requests: data stopped updating but there are no errors; the dashboard shows stale values while the healthcheck passes; the provider must have stopped publishing; a column has been quietly empty for weeks; an exception is swallowed somewhere; the scheduled job didn't fire overnight while the laptop slept; the loader returns an empty dataframe without complaint; write a staleness monitor for every layer; the last update was days ago yet everything looks fine.

Here a layer is one part of the system with its own output: a loader, a journal, a computed field, a dashboard row.

**When not to use:** when the failure is loud — the process crashed with an error and it is visible; the
question of whether the data itself is correct on the merits. Nor cars, engines, appliances or other physical machinery.

**Steps — find:**
1. Do not accept "the source is to blame" without a run that shows it (a live request, the actual contents
   of the file).
2. Look for places where an error turns into silence: `except: pass`, `except: x = None`, a failure turned
   into an empty DataFrame, an error caught into a variable and never printed. And next to them:
   - dates in a file are in one format (appending in another format breaks the parser from the next run on);
   - a cache of raw downloads is not treated as eternal ("file exists and has more than N rows — skip");
   - the path to a data directory is found by a marker, not by `parents[N]`;
   - the column names the reader expects match the file;
   - a nullable field is read as `x.get(k) or default` — `.get(k, default)` does not catch an explicit None;
   - when combining series of different objects, drop missing values of the key series before taking the
     last value (in pandas, `.dropna()` before `.iloc[-1]`);
   - a hard-coded list of items to download has not drifted from the list discovered at run time;
   - schedule: a scheduler job on a sleeping machine does not fire at its scheduled time (in launchd,
     `StartInterval` is skipped during sleep, `StartCalendarInterval` fires on wake, several missed runs
     become one run, `man launchd.plist`; cron skips during sleep) — look at gaps between runs in the log.
3. Ask: what would become false if the layer or the data did not exist? "Nothing" — the wrong signal was
   chosen (in detail — skill `proxy-success-check`).

**Steps — close the class, not the case:**
4. Do not guess the schema silently: no known column name matched — raise an error listing the actual
   columns.
5. The layer health check verifies that the value reaches EVERY named reader, that loaders return non-empty series, and
   that CSV schemas match the expectation — not that the file exists.
6. Layer health lives in the process's state file (its snapshot), not only in the log. One list of all layers,
   kept in one place in the code, pre-fills the field with every layer at a "never ran" status; the test
   iterates over that list itself. The state
   type is decided by the latest event in time, health by the age of the success, for example: recent success; the last
   success is too old; the latest run failed; the latest run was skipped; never ran. A skip is an event too (record the last skip); an unparseable timestamp → "the last success is too old".
7. The silence threshold comes from the code's schedule; an unknown process age is not counted as youth. The
   health check's report names what exactly was accepted (e.g., "accepted: process too new to judge"), not "all ok".
8. Every exception path in the main run alerts. A module whose output others consume publishes the age of its latest output.
9. Accept "the source just publishes rarely" only with proof of contact: this file advanced, or a neighbour
   in the same group did, or the file was not lagging before the run either. `rc=0` is a fact of launch,
   not contact. The mutation "remove the proof check" must bring the health check down with an assertion.
10. A journal of observations written when they happen, outcomes filled in later: search for holes by iterating from the FIRST entry. The outcome window is open — an
    entry marked as filled in later; it has closed — an explicit gap entry (outcome "no observation", reason
    named); do not backfill silently. Every entry records when it was captured, how long after the event,
    whether it was captured on schedule or filled in later, and whether the outcome window is still open; the journal file is listed wherever the project declares
    its state files. Filling in later is allowed only if the entry is indexed by a date from already built series
    and gives the same value a scheduled run on that day would have given; an entry that depends on "now" is, when
    filled in later, a forged observation.
11. Run a new check right away on known-good cases (must pass) and known-bad ones (must be caught) before
    wiring it into the output; a check catches only what requires a deliberate action.
12. An edit to live code — restart and verify with skill `live-restart-verification`.

**How to check it worked:** the guard turns red on the reproduced case and on the check mutation (a green test
does not mean the right mechanism: assert the cause, not a count, and make sure the test fires when exactly
the logic it was written for is switched off); the live process's state file has the status of every
layer from the list of layers; the health check's report lists what was accepted.
