---
name: effective-sample-size
description: Choose the unit of analysis and compute the effective number of independent observations before intervals, p-values and conclusions. Use when observations are few and a denser stream is sought, when computing over a pool of objects, windows, adjacent time steps, analogues, autocorrelated series, or a bootstrap.
---

# Unit of analysis and effective number of independent observations

**When to use:** an interval, `p`, hit rate or correlation is computed over a pool of different
objects, over adjacent time steps, over historical analogues that were found, over events with
overlapping outcome windows, over autocorrelated series; a bootstrap or Newey–West has to choose a
block length.
Typical requests: how many independent samples do I really have; p-value looks too good on data pooled across users; is my confidence interval too narrow; overlapping outcome windows inflate n; block length for the bootstrap; Kish design effect for unequal clusters; Bartlett correction for correlated series; count episodes instead of time steps; significance across correlated sensors

Here a denser stream means more frequent observations of the same process.

**When not to use:** a single direct measurement, where there is one observation and independence is not in question; choosing a method — that is what `method-regime-before-tool` does.

**Steps:**

1. **Name the unit of analysis before counting:** object, calendar episode, cluster or time step.
   Different objects are different populations: compute the result for each, then the median or a
   sign test across objects; stratify by the shared environment state that shifts the outcome for
   all objects at once — before conclusions; a pool is only for collecting data.
2. **Group analogues by calendar episodes.** Adjacent time steps of one episode are one case; count
   `n` in episodes, not in time steps (analogues without a time axis — by independent foci: adjacent
   parts of one focus are one case).
3. **Unequal clusters** — Kish effective size `n_eff = (Σwᵢ)²/Σwᵢ²`. With weights per event this is
   `1 + CV²(cluster size)`; with weighting per cluster the correction is identically 1.
4. **Overlapping outcome windows** — `τ_int = h/ḡ` (`h` — outcome horizon, `ḡ` — gap between
   clusters): the number of windows covering one point in time; at `h ≤ ḡ` it equals 1. Simpler to
   remove by definition: the gap is no smaller than the outcome horizon.
5. **Correlation between objects.** When objects are strongly correlated, the number of independent
   units is much smaller than the number of objects: significance over the pool and aggregate
   quality metrics are inflated — compute and name the effective number of objects.
6. **Correlations on autocorrelated series** — for each one compute `N_eff` and give the effect
   interval from it. If `p` was obtained on phase surrogates, autocorrelation is already accounted
   for in it: `N_eff` sets the width of the interval, not the significance level; do not add them
   up. Check whose property it is: for raw levels of a persistent series `N_eff` is small, for their
   differences (e.g., log differences) `≈ N`. If the interval cannot be computed, the result is marked not tested (`UNTESTED`). If the project has shared
   functions for effective `n` and the interval, import them rather than rewrite; otherwise one
   function by Bartlett's formula for the correlation of two series
   `N_eff ≈ N/(1 + 2·Σρ_x(k)·ρ_y(k))`, summing lags up to a limit fixed in advance, kept in one place and imported, not copied into each script.
7. **Bootstrap — read the code:** is it actually block-based (the function's name may lie). For
   non-overlapping events an IID bootstrap is correct. For a persistent series take the block length
   from the actual autocorrelation length and cross-check with at least two lags (short and long)
   and Newey–West.
8. **Apply an asymptotic formula within its domain:** write out the condition as a number (e.g.,
   `c/√n ≪ 1`) and mark answers outside it.
9. **Do not assign correction multipliers "conservatively";** derive them by a mechanism; check a
   corrected correction on an observation that did not go into it.
10. **Comparing two groups** — not one shared spread for both: `Var(ln R̂) = c_A²/n_A^eff +
    c_B²/n_B^eff`, each group has its own `c` and its own effective `n`.

**How to check it worked:** every estimate in the report names the unit of analysis, the raw and
effective `n`, and the correction method; the interval is built from the effective `n`; bootstrap
results on two lags and Newey–West agree, or the disagreement is shown.
