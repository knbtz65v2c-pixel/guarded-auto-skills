---
name: run-evidence-file
description: Save a run's output so that it remains evidence — a separate immutable file per run, with a run label, a header, and full output on a red outcome. Use when a run of tests, gates, calibration or a measurement writes its result to a file a report will later cite; when a repeated run writes to the same file; when a conclusion about the cause is drawn from an empty stderr or from a line missing in the output.
---

# Run evidence — a separate immutable file

**When to use:** the output of a run (tests, gates, calibration, measurement, sweep) is written to a
file, and a report, a comparison or a search for the cause of a red run relies on that file; runs are
repeated, including from different sessions; a conclusion about the cause is drawn from what is absent
in the output.
Typical requests: the rerun overwrote the results file; keep each run's log as a separate timestamped file; stderr was empty so nothing went wrong; the report links to latest.txt; save the complete stdout and stderr of a failed run; where is the log of yesterday's red run; evidence lost after rerunning; nobody can tell which run produced these numbers.

**When not to use:** a one-off command whose output is read right away and is not referred to anywhere; a
log that by design is append-only and carries a label on each record itself.

**Steps:**
1. The evidence file's name carries the run label (time and PID); if a file with that name already
   exists, the script that writes the file refuses rather than overwrites.
2. In the file header: run label, commit, PID, start and end time, interpreter, exit code.
3. A file with a fixed name (such as `latest`) is only a pointer to the evidence path, with the first
   line "NOT EVIDENCE".
4. On a red outcome, save next to it the raw stdout and stderr of ALL child processes in full, not the
   tail.
5. Save the numbers of a green run too — under the same conditions a red run will have (a single launch
   and a launch inside a batch are different conditions): otherwise there is nothing to compare the red
   one with.
6. Before relying on a line being absent from the output, check that this line reaches the output at
   all: plant a known print and find it. An empty stderr may mean "nobody reads it", not "diagnostics are
   silent".
7. Return a child process's diagnostics in the result structure (JSON), not in a stream the calling code
   may discard.
8. Commit the evidence a report cites, or put it in a permanent project directory — not in the session's
   temporary directory.

**How to check it worked:** every file a report cites has the run label, commit and exit code in its name
and header; a second launch with the same name refuses; a red run has full stdout and stderr next to it;
the planted known print is found in the output.
