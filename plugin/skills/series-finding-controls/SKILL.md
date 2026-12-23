---
name: series-finding-controls
description: Separate a real finding in a time series from one produced by the spectrum or the processing — phase-randomized surrogates, the Slepian form, the linear budget of extremes. Use when a cycle, period, resonance, significant peaks, a precursor pattern before an event, or a risk-predictor metric has been found in a data series.
---

# Three controls for a time-series finding

**When to use:** in a data series (any field) a cycle, "significant peaks", a resonance between series, a pattern
before a large event, or a metric that seems to predict an extreme has been found — before explaining it by a
mechanism.
Typical requests: found a recurring cycle in the data; the periodogram shows a strong peak; is this periodicity real or an artefact of smoothing; the moving average reveals oscillations; the same shape appears before every crash; this indicator rises ahead of extreme events; is the spectral peak significant against red noise; two series seem to resonate; the seasonality looks suspiciously regular.

**When not to use:** a finding that is a direct event in the records (a transaction, a failure, a request) rather
than a feature of the spectrum; a single observation without a series. Nor menstrual, sleep or other body rhythms, nor television shows.

**Steps:**
1. **Check the counting method.** Name what is counted: a peak, a hump, or a local maximum. Do not count
   neighbouring maxima of one hump as separate findings. Check whether the series is stitched together from
   incompatible measures and whether different quantities are mixed in it.
2. **Choose the null hypothesis to fit the nature of the series.** For a near-random walk — AR(1) red noise, not
   white noise: such series themselves regularly produce large peaks at long periods.
3. **Control 1 — phase-randomized surrogates.** They preserve the power spectrum and autocorrelation and destroy
   only the phases (for a series with uneven sampling or gaps — surrogates from a fitted autocorrelation model at
   the same observation times, spectrum by the Lomb–Scargle periodogram). Run THE SAME processing pipeline (with
   all smoothing and derived features) on a hundred surrogates. If the finding does not fall outside their distribution,
   it was produced by the spectrum or the filter (the Slutsky–Yule effect: a moving average of a random series
   produces cycles).
4. **Control 2 — the Slepian form for a pattern before an event.** From the spectrum of the series itself build
   the conditional form `E[x(t₀+τ) | x(t₀) = A] = A·ρ(τ)` and compare it with the found pattern. If they match, the
   pattern is the geometry of autocorrelation and will appear before any large event regardless of its cause.
5. **Control 3 — the linear budget of extremes.** Check whether the frequency of large events fits within what the
   series gives without any mechanism. If it fits, write "within the linear budget, no mechanism required" —
   rather than calling it coincidence, luck or noise. Above the budget — there is something to look for.
6. **A metric computed over a window that contains the event itself — check for reverse causation:** the event
   may raise the metric by itself. The predictor must be computed in advance and not be contaminated by the event
   (e.g., computed on a window that ends strictly before the event window begins).

**How to check it worked:** the finding has a number against the surrogate distribution under a suitable null
(how many runs out of N gave as much); the pattern is compared with the Slepian form; the frequency of extremes is
checked against the linear budget; the counting method is named.
