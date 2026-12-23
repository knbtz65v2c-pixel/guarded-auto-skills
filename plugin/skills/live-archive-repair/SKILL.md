---
name: live-archive-repair
description: Safely edit a live data archive (source tables, journals, state files) — copy, journal and provenance before the swap, derived columns, consequences of a rollback. Use when you need a top-up, overwrite, backfill, merge, rollback or migration of a file that a live long-running process writes.
---

# Safe repair of a live archive

**When to use:** a top-up, overwriting cells, a backfill, merging exports, a rollback or a migration of an
archive file or a state file that live processes read or write (a long-running process, cron).
Typical requests: patch missing rows in the production CSV; fill the gap in the history table; the collector overwrote my manual fix; undo a bad write to the state file; merge an old export into the archive; derived columns stayed empty after the top-up; rewrite cells while the background process is running; migrate the journal to a new schema

Here a top-up means appending missing rows to the file.

**When not to use:** a file nobody reads in production — a draft in a temporary folder; an edit to code,
not to data.

**Steps:**
1. Find everyone who writes this file: `grep` by the file name, not by a function name. If a live
   long-running process writes it, edit between its download cycles; take the cycle boundary from the writer's
   own log: a line saying the cycle has finished, with the count of processed objects equal to the full list, means
   the cycle is complete.
   A second writer or a suspect lock — skill `shared-file-writers-and-locks`.
2. Write only through one write function that keeps provenance and a journal (the project's own, if it has one;
   otherwise one function of your own per project with the same write-ahead order), not with your own `to_csv` or `os.replace`
   (in another language — your own write or file swap). Write-ahead order — bookkeeping before the
   irreversible step:
   1. a copy of the file, md5 "before";
   2. a journal of cells or rows — what changes into what;
   3. provenance with status `pending`;
   4. atomic swap — a temp file in the same folder + atomic rename (in Python, `os.replace`); md5 "before"
      is re-checked at the moment of the swap, the candidate is verified by reading it from disk;
   5. provenance `done` with md5 "after", read from disk.
3. Dry-run first. It must run ALL bookkeeping steps in a sandbox, including writing provenance —
   otherwise a bookkeeping error surfaces only on the live file.
4. Top up derived columns with the same code that builds the derived columns in normal runs (a file without
   derived columns — a state JSON, an append-only journal — the step does not apply). After a manual merge,
   compute the derived columns separately and check non-emptiness of all columns derived from the edited
   field, not only the field itself. Routine appends of new rows do not rewrite existing rows — the gap will not close
   by itself.
5. Merging with the old file — drop duplicates by the composite key (all identifying columns). The safety
   check is "no existing key disappeared", not "the row count did not drop".
6. Fix a defect in the reading logic (a partial state silences the `x or fallback` fallback, `setdefault`
   for a growing state) in the consumer — check completeness, not the presence of the container. A one-off
   backfill fixes the records it found and stays silent about the ones it did not.
7. The fix's test hits the real consumer's format and fails on the old code — verify by running both
   versions. The test does not write live files: the paths it writes are overridden, the temporary file is
   set before the module is imported, and the test separately asserts that the live file did not change.
8. After the write, compare the md5 from provenance with the file on disk. The file was overwritten by the
   live process — write again; the mode is idempotent.
9. If the edit was rolled back, check what managed to happen between the write and the rollback (a run of
   the system over the corrupted data). Quarantine any produced artifact with provenance; do not delete it.
10. Re-validate everything that was validated on the repaired data; until re-validation it is marked not
    tested (`UNTESTED`). For an interval over overlapping observations — block bootstrap. Whoever is responsible
    for the data decides whether the repaired data may be used.

**How to check it worked:** in provenance `pending` changed to `done`, md5 "after" matches the disk; derived
columns (if any) are non-empty across the whole edited range; no key disappeared; a test that makes the
provenance, journal or verification step fail shows the file stays byte-for-byte unchanged.
