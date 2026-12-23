---
name: instrument-calibration
description: Calibrate a measuring instrument (detector, estimator, validation scheme) on planted cases so that the calibration proves what it has to prove. Use in time-series and data research before reporting a number or a not-found verdict, when calibration on synthetic data has passed and the instrument is about to be called verified.
---

# Calibrating a measuring instrument

**When to use:** before reporting a number, "not found" or "no effect" produced by a detector, a
model estimator or a validation scheme; when calibration on synthetic data has passed and you want
to declare the instrument verified. The order is fixed: distinguishing question (name two
hypotheses and a quantity that differs between them, write down the expected value under each
before computing) → calibration on planted cases with a known answer → data, only after the
calibration has passed. This skill covers how to calibrate.
Typical requests: does my detector actually find a planted effect; how often does it fire on pure noise; power of the test at this series length; detection drops as the amplitude grows; minimum detectable effect; block placebo instead of shuffling; the estimator only recovers its own synthetic parameters; validate the method on fake data with a known answer

**When not to use:** a direct deterministic computation where there is no detector and nothing to calibrate (a sum over a column); a calibration that has already been accepted — a second attempt after a failed calibration is not allowed: a failure closes the measurement, it does not open another try.

**Steps:**

1. **Shape of the planted effect = shape of the instrument's question.** Before changing the
   statistic, check that the planted effect has the shape the instrument asks about and is not
   "convenient" for one of the schemes being compared. Otherwise you compare not the schemes but
   their match with the planted effect.
2. **Calibrate under the conditions of the measurement itself:** at each real series length and at
   the real event density; inject the effect into a surrogate of the real response.
3. **Power and false positives as intervals,** not as a point frequency over a dozen runs:
   enough seeds per length for the interval to be narrower than the difference to be seen (e.g., 100),
   Clopper–Pearson interval.
   **Monotone response and zero at zero** — run a series of planted effects of growing amplitude:
   detection must grow, not fall; at a zero planted effect the instrument gives zero. (For an
   estimator of a continuous parameter, instead of power and false positives — bias and interval
   coverage at the planted values; monotonicity — the estimate grows with the planted value; zero
   at zero — the estimate is zero for a zero planted value.)
4. **A grid instead of a single point:** periods, phases, amplitudes, thresholds, decay rates, gaps
   at different phases, scale jumps. A constant that changes the set of detected events is a
   hyperparameter: call it provisional and print its influence.
5. **A battery of detectors instead of one scheme.** Run the scheme on planted effects of different
   shape: linear stationary, "works only at the extremes", nonlinear (U-shape), interaction, sign
   change across regimes. A pooled zero or negative is not a verdict but a signature: check whether
   it is a sign change across regimes, a nonlinearity or a conditional effect ("pooled negative +
   strong within regimes" is the signature of a sign change).
   Run every finding through the battery — (a) by regime, catches a sign change; (b) conditional
   correlation at the extremes |z|>1, catches "works only at the extremes"; (c) rank-based or
   nonlinear — U-shape, monotonicity; (d) interaction. For a detector of structure in a single
   series (cycle, period) — planted cases of the same logic in its own terms: periodicity constant
   over the series, periodicity only on part of the series, change of period or phase across
   regimes; battery — (a) by regime, (b) by parts of the series; the shapes of a relation between
   two quantities (U-shape, interaction) and items (c), (d) do not apply to it. For an estimator of
   a model parameter — the same: a parameter homogeneous over the data; a parameter different on
   part of the data; a parameter that changes across regimes; battery — (a) by regime, (b) by parts
   of the data.
6. **Block placebo:** circular shift by blocks, not element-wise shuffling (that destroys
   autocorrelation and inflates significance). You need a distribution from hundreds of
   realizations and `p` as the tail share. When the claimed effect has both a direction and a
   timing, use two placebos: random direction and random timing.
7. **Separate invertibility from applicability.** Synthetic data from the same model the estimator
   assumes proves only that the estimator inverts its own generator. Applicability is a
   goodness-of-fit test: does the estimated model predict statistics that were NOT built into it
   (e.g., the shape of the distribution of an aggregate quantity, three-point correlations). Check
   whether a model quantity (e.g., a latent state, a rate or a temperature-like parameter) has been mapped onto the data by fiat
   without a check. This is the case of a check without an independent reference: it compares the
   function with itself — that is consistency, not correctness.
8. **Print the instrument's threshold as a number next to the result;** a negative result — with
   the MDE (the effect size that would have been detected).
9. **Loss of reference forbids a negative conclusion.** An instrument whose threshold is taken from
   the past range goes blind after the amplitude shrinks: it must publish "reference lost";
   "zero events" does not mean "no phenomenon". The criterion uses no time-dimensioned quantities:
   a second copy of the instrument started afresh alongside it, and a comparison of the threshold with the latest range it
   measured.
10. **A threshold invented after counting does not count** — the one written down before counting applies; a control
    added after counting is marked post-hoc.
11. **When handing over, name what the result depends on** (model, mapping, window, number of
    objects). A result that survives without the model that produced it is sturdier.
12. **Compute power over the full list of planted events** (for an estimator — bias and coverage
    over the full list of planted values), not over the reported ones — the check "every reported
    result is correct" is true for an empty instrument. The reference answer is your own
    implementation, independent of the module under test.

**How to check it worked:** next to the result stand the shape of the planted effect, power and
false positives as intervals at the real length (for an estimator — bias and interval coverage),
the grid, the battery outcome, the status of the goodness-of-fit test (passed, or "applicability
not checked"), the threshold and MDE as numbers, and post-hoc marks.
