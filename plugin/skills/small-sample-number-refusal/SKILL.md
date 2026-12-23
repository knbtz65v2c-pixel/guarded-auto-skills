---
name: small-sample-number-refusal
description: Do not report a proportion or probability from a small number of observations — always the Wilson interval, the point hidden below a derived threshold, a coverage threshold on the one-sided bound. Use when a proportion, success rate, coverage or probability is computed from a few runs in an accumulator, check or report.
---

# Refusing to report a number on a small sample

**When to use:** a proportion, probability, firing rate or interval coverage is computed from a few
observations — in a run-history accumulator, a quality check, a calibration table, a report. A number
from one or two observations looks more precise than it is: "1 of 1" and "0 of 1" are equally
empty, yet they read as opposite claims.
Typical requests: success rate is 100% after two runs; 1 of 1 passed, so the pass rate is perfect; confidence interval for a proportion with few trials; hit rate from three observations; how many runs before the percentage means anything; the coverage threshold says PASS on a handful of cases; print the percentage even though n is tiny; zero failures out of five, what is the true failure rate.

**When not to use:** when there are many observations and the interval is narrow; a deterministic quantity such as a file size or a line count.

**Steps:**

1. **For a proportion, always compute the Wilson interval.**
2. **Derive the threshold on the number of observations, do not assign it:** the smallest `n` at
   which the interval at the extreme outcome (all successes or none) is already narrower than half
   the scale.
3. **Check that the denominator is non-empty separately from the run counter.** Some runs have an
   empty denominator (no case in the run reached a decision) — then the interval is again the
   whole scale.
4. **Below the threshold, return `None`.** The calling code marks the quantity as unknown and does
   not substitute one or the mean for it.
5. **Print the interval even when the point is hidden** — otherwise the refusal reads as "no data
   at all".
6. **Build a coverage threshold on the one-sided lower bound against the declared floor,** not on "the
   two-sided interval covers the nominal value". When `n < n_min`, the verdict is INCONCLUSIVE, not
   PASS.
7. **Interval from empirical quantiles:** derive the order-statistic indices from the identity —
   the expected coverage between the i-th and j-th of `K` order statistics equals `(j−i)/(K+1)`;
   "nearest" quantiles systematically undercover.

**How to check it worked:** on input 1/1 the function returns `None` and the interval 21–100 %, on
0/1 — `None` and 0–79 %; on 45/50 — 90 % and 79–96 %; five runs with an empty denominator give
`None`, not a number; the threshold at `n < n_min` prints INCONCLUSIVE.
