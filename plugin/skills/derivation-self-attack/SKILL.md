---
name: derivation-self-attack
description: Nine attacks on your own mathematical derivation before you rely on it. Use in research when a formula, correction, threshold or law has been derived and you need to try to refute it, find an error in the derivation, or check whether a correction was fitted to the answer.
---

# Attacking your own derivation

**When to use:** a formula, correction, threshold or law has been derived — before presenting the result or
plugging it into further work; a request to "try to refute it".
Typical requests: is my formula correct; poke holes in this derivation; does the approximation still hold here; sanity-check the closed-form result; did I plug in the right constant; the correction looks tuned to the answer; where does this proof break; check the limiting case

**When not to use:** a number taken straight from the data without derivation (an empirical share, an event
count); a code change that contains no mathematical derivation.

**Steps:**
1. **Domain of validity.** For every approximation, write the domain down AS A NUMBER and flag the answers that
   fall outside it.
2. **Equivalence of observations.** Are the units the formula treats as identical actually identical: unequal
   cluster sizes (design effect `1 + CV²(size)`), overlapping outcome windows (a cluster defined by a gap shorter
   than the outcome horizon), within-group spread larger than the pooled one; in a derivation without a sample of
   events — the same questions about its units (unequal contribution, overlap of the regions that delimit the
   units).
   Before correcting, ask whether the defect can be removed by definition — weight clusters instead of events
   (equal weight per cluster), take the gap no shorter than the outcome horizon.
3. **Origin of plugged-in constants.** Which quantity does the identity the constant comes from refer to. A sign of
   error: a formula from extreme-value / tail theory (an identity about exceedances over a high threshold), while
   the quantity plugged in was computed over the whole sample.
4. **What is compared with what.** Is it the same quantity in meaning (the spread of a null distribution is not
   the standard error of an estimate). If the conclusion holds even with the wrong comparison, recompute it with
   the right one anyway: a correct conclusion for the wrong reason is not a confirmation.
5. **The remaining attacks on the list:** normality · estimator bias · unequal groups · the functional form itself
   (in a derivation without a sample and estimates — only the functional form; mark the statistical attacks as
   not applicable).
6. **Bounds outside the derivation's configuration.** Change the setup of the object and the data one axis at a
   time (e.g., series length, input type, definition of a key parameter, system size, topology) and see whether the bounds
   of the result hold.
7. **Report separately:** what held and what was corrected.
8. **Test the correction on an observation that did not enter its derivation:** from the corrected and from the
   raw formula derive the expected value for the data at hand and compare it with the observed one (no
   observations — compare with an independent special case that did not enter the derivation: an exact solution,
   a limiting case, a numerical computation).
9. Your own check does not replace an independent one: a blind spot is not visible to the same thinking that
   created it. For a significant result get a second, independent look — a separate subagent given the work
   without your own reasoning about the process, or a standard review.

**How to check it worked:** for each of the nine attacks an outcome is recorded (held / corrected / not
applicable — with the reason); answers outside the domain of validity are flagged; the corrected formula
predicted an observation that did not take part in its derivation, and the raw one did not (no observations —
it matched an independent special case, and the raw one did not).
