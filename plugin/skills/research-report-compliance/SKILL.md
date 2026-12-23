---
name: research-report-compliance
description: Check a research statistical report against the reporting rules before submission — N_eff and interval, multiple-testing correction over the whole family, flow or stock, permutation p as (k+1)/(N+1), claim statuses, biases. Use when submitting, auditing or revising reports with correlations, p-values, ratio metrics and other performance metrics.
---

# Research report compliance check

**When to use:** submission, external audit or revision of finished research reports with correlations,
p-values, shares of "significant" results, ratio metrics and other performance metrics, and claim statuses.
Typical requests: review the research report before submission; p = 0.0000 from a permutation; correlation without an effective sample size; how many hypotheses in the correction family; is this a flow or a stock; a ratio metric reported without its interval; the claims register lacks statuses; retracted conclusions still in the markdown headings

**When not to use:** an internal note with no claims of significance; the code itself rather than the report on
its results. Nor vehicle emissions, building, tax or safety inspections.

**Steps:**
1. **`N_eff` for every correlation** on autocorrelated series, and the effect interval from it. Phase-randomized
   surrogates have already accounted for autocorrelation in `p`; `N_eff` sets the width of the interval — do not
   add one to the other. `N_eff` depends on how the series is prepared (levels or log differences). For a panel of
   objects, account for the correlation between them — how many independent objects there really are.
2. **Multiple-testing correction over the whole family of the actual search**, not over a group within a table;
   the family includes candidates chosen after looking at the window. Expanding the family after the count is
   post-hoc; an outcome written down before the count is not rewritten. A change of setup (direct → inverse) does not weaken the
   correction; check whether the same phenomenon "passed" twice.
3. **Flow or stock** — before reporting a quantity as a direct count, state whether it is a flow (amount per period) or a stock (accumulated level).
4. **Permutation `p` as `(k+1)/(N+1)`.** A value below `1/(N+1)` (`p = 0.0000` at 400 permutations) cannot come
   out of the scheme — look for `k/N`.
5. **Inflating biases:** confirmations on the full sample instead of a held-out one — mark them in-sample; a
   procedure claimed to account for dependence between observations really does so (a name containing "block" is
   no proof); a ratio metric with an empty denominator at small `n`; a share of the total contributed by the top
   few observations; optimism of a replay of past decisions — access to information not available at decision time
   (in a replay or simulation program — e.g., an outcome evaluated within the same time step as the decision that produced it,
   i.e. looking inside the current time step), and the costs of switching between decisions (fees, delays) set to zero.
6. **A status instead of "confirmed":** one fixed list with each status defined, for example `CONFIRMED` (reproduced by a run), `PARTIAL` (holds on
   part of the scope), `UNTESTED` (not run yet), `INFERRED` (derived from other results, not run directly),
   `BLOCKED` (could not be run), `RETRACTED` (withdrawn), with
   Scope, Version, Limits — in a claims register, both active and retracted. Mark statuses
   assigned retroactively as post-hoc. Do not call precedence causation.
7. **Name open items** instead of closing them with the word "done".
8. **Line-by-line reconciliation of all `*.md`:** outdated material is not presented as current, headings and
   markup do not rest on retracted conclusions, there are no hard-coded numbers in `README`, paths pointing outside
   the project are explicitly marked (e.g., with a fixed prefix). Machine check down to zero findings. The counting is done by one implementation of the rules: if the
   project has one, import it, do not rewrite; if not, write it once in the project and reuse it for every report.
   It checks:
   - every reported correlation has `N_eff` (Bartlett: `N_eff ≈ N/(1 + 2·Σρ_x(k)·ρ_y(k))`, lags up to a limit set in
     advance) and an interval computed from `N_eff` (e.g., Fisher's z with `N_eff − 3`), not from `N`;
   - the multiple-testing correction is applied over a family whose size equals the number of tests in the log of
     tests actually run;
   - no permutation `p` is below `1/(N+1)`;
   - every claim in the register has a status from step 6, a scope, a version and limits;
   - `README` contains no hard-coded numbers and paths pointing outside the project are explicitly marked.

   Each violation is printed as one finding with file and line; zero findings is the pass.
9. Reproducibility of the numbers — skill `research-result-revalidation`; bounds of the result outside the
   derivation's configuration — skill `derivation-self-attack`.

**How to check it worked:** the machine check of `*.md` gives zero findings; the family size in the correction
equals the number of checks actually made; no `p` is below `1/(N+1)`; every claim in the register has a status, a
scope and limits.
