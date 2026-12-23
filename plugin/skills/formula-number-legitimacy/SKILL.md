---
name: formula-number-legitimacy
description: Check the legitimacy of every number in a formula or threshold — derivable, a convention, or measured on data — and replace the measured ones with a computing mechanism. Use before publishing or implanting a formula, correction, quantile or threshold in research or production code.
---

# Legitimacy of every number in a formula

**When to use:** before publishing a formula, correction or threshold and before implanting it into code; the
formula contains numbers, "conservative" multipliers, frozen quantiles.
Typical requests: where does this 1.5 multiplier come from; is this constant fitted on the data; hard-coded threshold in the code; magic number in the formula; replace the frozen quantile with an expanding one; why 0.7 and not 0.6; the cutoff was tuned on last year's data; justify every coefficient before release

Here "implanting" means putting the formula, correction or threshold into working code.

**When not to use:** a number declared as a convention and named as such (a reporting threshold, a step size);
code without formulas or thresholds. Nor infant feeding, chemistry or cooking recipes.

**Steps:**
1. Write out all numbers of the formula — constants, multipliers, thresholds, quantiles.
2. Assign each one to one of two legitimate kinds:
   - **derivable** — set by the structure of the model and reproducible without data (`π²/8`, `√(2/π)`, a root of
     an equation, `z_{1−α/2}` for a given `α`);
   - **declared convention** — part of the setup, named out loud and replaceable by the reader (`α`, target
     power, e.g., forecast horizon).
3. Put the remaining numbers — those measured on data — through three checks:
   - reproducibility — will the number change if the data are different tomorrow;
   - derivability — will an outsider obtain it again by a single written procedure;
   - honesty of error — does the number carry its own uncertainty.

   If even one fails, it is not a constant but the memory of a single measurement.
4. Before measuring, check whether the number can be removed by definition. Examples: unequal clusters →
   correction `D_size` via Kish's effective size `n_eff = (Σwᵢ)²/Σwᵢ²`: with weights per event
   `D_size = 1 + CV²(cluster size)`, with weighting per cluster (`wᵢ ≡ 1`) `n_eff` equals the number of clusters
   and `D_size = 1` identically; overlapping windows → `τ_int = h/ḡ` (the number of windows covering one time
   point), equal to 1 when `h ≤ ḡ`.
5. Whatever is not removed by definition — replace with a computing mechanism, or record as a named estimate:
   definition, sample, uncertainty, update rule.
6. A template mechanism for a quantile threshold in production code: an expanding quantile over the object's own
   history up to the decision point, refusal "n/a" when the support is too small, printing the threshold and the
   support size.
7. Do not assign the direction of the shift in the result in advance — the mechanism may give either more or less
   than the old figure.
8. Name offenders of the same class noticed along the way, and do not touch them without the user's go-ahead.

**How to check it worked:** every number of the formula has its kind recorded — derivable, convention, mechanism,
or estimate with an interval; no literals measured on data remain; the mechanism answers "n/a" on a short history
and prints the support size.
