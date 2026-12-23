---
name: research-result-revalidation
description: Re-validate a research result before relying on it — run the script instead of reading the report, check it with its own code, mark it UNTESTED after the data are fixed, and recompute with a block bootstrap. Use in research before citing or implanting a result, and after the data have been rebuilt.
---

# Re-validating a research result

**When to use:** a research result is about to be cited, built into the production system, or handed over as
a folder; the data on which the result was validated have been fixed or rebuilt.
Typical requests: can we still rely on the earlier finding; rerun the old study script; the data were rebuilt, does the effect hold; the research script no longer starts; numbers in the report do not match the data on disk; bootstrap confidence interval with overlapping windows; a quantile threshold over the whole history leaks the future; hand over the research folder

Here "implanting" means building the result into the production system.

**When not to use:** a result obtained right in this turn and not yet written anywhere; the question of what to do
with the result next.

**Steps:**
1. **Run the research script** instead of reading the report. If it does not run, its numbers do not go into
   decisions until the script is restored.
2. **Self-containment.** Everything the script reads apart from its input data lies next to it and is
   committed; `exec(open(...))` by an absolute path into the session's temporary folder is forbidden.
3. **When moving code into the production system,** look for look-ahead — for example, a threshold as a quantile
   over the whole history (`np.nanquantile(m, 0.05)`).
4. **Check the earlier result with its own code** — reuse the original's functions instead of writing the
   preparation anew.
5. **Data fixed — everything validated on them is marked not tested (`UNTESTED`)** until re-checked. Do not expect the effect
   to survive: corrupted data shift the effect towards the finding.
6. **Recompute with the measure of instability the nature of the result allows:** if the result rests on a sample
   of observations — a confidence interval by resampling, and with observations dependent within a window
   (e.g., forecast windows overlap), resampling in blocks; if the result is deterministic, without a sample —
   the spread from varying the free conditions of the computation (grid step and bounds, convergence tolerance,
   initial state). Show the old and the new picture side by side: the size of the basis (how many observations or
   how many condition runs), the effect size, the bounds of the spread.
7. **Reconcile report numbers with the data on disk** using a smoke test. To support it: a list of environment
   dependencies with exact versions (in Python — `requirements.txt`), a single registry of thresholds and seeds
   (e.g., `config.py`), a data manifest with source and checksum; in the report — both the name under which the source
   file was obtained and its name on disk.
8. **A negative result — stated narrowly:** "the earlier justification does not hold on the new data", not "there
   is no effect". The decision — keep, remove, run a new out-of-sample check — belongs to the user.

**How to check it worked:** the script ran from the repository with no files outside it and reproduced the
report's numbers; the smoke test gives zero discrepancies; the result on fixed data has an "old / new" table with
intervals (a result without a sample — with the spread over the computation conditions from step 6) and a
recorded status.
