---
name: safe-code-change
description: Change and delete live code with proof that behaviour did not change — a copy in backups, reading the whole range, a literal reference from the diff, a runtime run and an output hash. Use for refactoring, extracting a function, deleting dead code, or a claim that behaviour did not change.
---

# Changing code without changing behaviour

**When to use:** extracting a function, refactoring, deleting "dead" functions, a large edit to live system
code; the commit is about to say "equivalent" or "behaviour unchanged".
Typical requests: remove unused functions from this module; clean out dead code; pull this block into a helper without breaking anything; is this refactor equivalent; it compiles, so it's fine; after deleting the old function a neighbouring helper broke; prove the output is identical after refactoring; back up the file before the big rewrite; rewrite this function but keep its results byte-for-byte.

Rule: delete code only by a range you have read, not by `def` boundaries found with grep — live helpers sit
between "dead" functions. A successful compile (in Python, `py_compile`) is not verification: you need a run
and a structural check of the output. Before large edits — a copy in `backups/`.

**When not to use:** a new file with no prior behaviour; an edit to text or documentation.

**Steps:**
1. Before a large edit — a copy of the file, saved separately from the object being edited, in a place set
   aside for backups (e.g., a `backups/` folder), so the previous version stays available after the edit.
2. Deletion: read the whole range being deleted. Do not use boundaries from a grep for `def` — live helpers
   sit between "dead" functions.
3. Write out the reference for the previous behaviour with a command from the saved text of the previous
   version, not from memory: take the lines that are absent from the new version, from the line-by-line
   diff between the previous and the new version of the object. The source of the previous version is the
   change history if the previous version is recorded there, otherwise the copy taken before the edit
   (step 1):
   ```bash
   # object under version control (in git):
   git show <commit> -- <file> | grep "^-"
   # edit not yet committed — the previous version is the last commit:
   git diff HEAD -- <file> | grep "^-"
   # object not in history — compare the pre-edit copy with the current file:
   diff <pre-edit copy> <file> | grep "^<"
   ```
   Requesting the whole previous version instead of the diff (in git, `git show <commit>^:<file>`) gives the
   whole file and easily leads you to a different slice.
4. Carry every quirk into the reference, including ugly ones (e.g., a missing `isfinite` where it "would
   logically belong").
5. Run an exhaustive comparison of the new version of the object against the literal reference: for a
   replacement — the replacing implementation; for a deletion without replacement — the same object without
   the deleted part, run through every public path that touched the deleted part (if no paths remain, that
   is the result — list the ones checked). Split the result into: strict equivalence on the common domain;
   the direction of the difference outside it (tightening is acceptable, loosening fails the test with a
   separate message); a justification of the tightening by a fact about the data, with a number; new
   parameters that the old formula did not have.
6. Check a claim of "the same result by construction" for two paths with one counterexample through both
   public paths, comparing the whole series. An invariant that both versions satisfy does not prove
   equivalence.
7. A mutation of the comparison prints the fact that it was applied (e.g., `assert mutated != original`); the case table has a value
   exactly on the boundary.
8. After every edit — a run in the working environment and a comparison of a stable fingerprint of the
   observable result with the previous one. The fingerprint depends on the nature of the object: for code
   with reproducible output — a structural hash of the output; for code without reproducible output (a
   reaction to an event, dependence on the current time, randomness, answers from an external party, side
   effects only) — the fingerprint is taken from what is reproducible: the sources of variation are pinned
   (fixed time, random seed, recorded external answers), and the recorded sequence of side effects or the
   observable reaction is compared. A syntax check without running (in Python, `py_compile`) does not
   replace a run.
9. Keep the full reference output (a reference-run file next to the code) fresh: it records what the output
   looks like. If that record is lost, restore it from several witnesses (API, reference output, surviving calls)
   until the hash matches.

**How to check it worked:** the structural hash of the output after the edit matches the previous one; the
exhaustive comparison against the literal reference gives zero mismatches on the common domain, and
mismatches outside it are listed with direction and number; the counterexample through both paths gives an
identical series.
