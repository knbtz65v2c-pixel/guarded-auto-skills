---
name: fair-comparison-design
description: Fairly compare a filter rule with acting on every event, or two forecasting procedures — a skip scored as outcome 0 over all events, an unconditioned control, equal admission rules and warm-up. Use in research and forecasting when comparing a filter rule, models or pipelines by cumulative score, per-event score or log score.
---

# Fair comparison of rules and procedures

**When to use:** a filter rule ("act or not") is tested against acting on every event; two forecasting procedures, models or
pipelines are compared by cumulative score; any rule changes the number of actions or forecasts.
Typical requests: does my alert filter beat acting on every event; the filtered version has a higher hit rate but acts less often; compare model A vs model B on historical data; skipped alerts should count as zero; a random filter with the same skip rate as a control; both models need the same warm-up; which forecaster scores better out of sample; head-to-head of two pipelines

**When not to use:** a single rule with no alternative, when there is nothing to compare with; the question of
why a rule works — that is analysis of the mechanism, not a comparison. Nor choosing between household products, coffee gear, recipes or purchases.

**Steps:**
1. **Count over ALL events.** For every event the candidate yields either the outcome of acting on it or
   the outcome of not acting — a refusal is a decision too, and its outcome is fixed in advance for the
   chosen metric: for a cumulative metric it is a neutral zero (in a per-event score, exactly `0`); for a forecast
   quality metric it is the score of a fallback output fixed in advance and substituted for the refusal. Compare
   pairwise with the alternative's outcome (acting on every event, the second procedure) on the same event, not inside the
   remaining subsample: shrinking the sample is part of the effect.
2. **Set up a depleted control** — a procedure that pays the same price as the candidate (same delay, same budget
   of observations, same set of inputs and same warm-up) but lacks exactly the working content by which the
   candidate is supposed to win: for a filter rule this is its condition (selection at the same frequency, but not
   based on the observation); for a forecasting procedure, its informative part (same output form, but features
   zeroed or shuffled). It separates the benefit of the working content from the price paid for it (delays,
   sample shrinkage, extra inputs).
3. **List how the candidates differ apart from the subject of comparison:** admission rules, warm-up (how many
   forecast errors with a known outcome a candidate needs before it starts producing outputs), source of observation density, set of inputs. Every difference is a
   competing explanation of the result.
4. **Plug in the real competitor** named in the specification, not a simplified imitation of it: its refusals are
   part of a fair comparison. Do not deplete its inputs: if its check requires inputs, provide them the same way
   as in its own validation.
5. **Separate two questions and do not mix them:**
   - "which full procedure predicts better" — an operational check on a common set of origins (the moments from
     which a forecast is built; in another comparison, a common set of events), the full procedure at each
     historical origin (not its parts separately), a refusal scored with the outcome fixed in advance in
     step 1;
   - "do the data distinguish the two model families" — only where both work at their own observation density (within their domain of
     validity); this is a post-treatment slice: selecting or conditioning on a quantity affected by the compared
     intervention itself answers a different question than the full effect, so the slice is descriptive — it is
     not a check and does not override the first question.
6. **Declare a pair with an empty intersection NOT MEASURABLE** — silence is read as absence of a difference.
7. **An infrastructure crash is neither a refusal nor scored as one** — it voids the measurement.
8. **Build the origin schedule independently of the surviving records** and reconcile by name: expected =
   completed ∪ explicitly excluded.
9. **If one family lies in the closure of the other,** a "loss" is indistinguishable from non-identifiability:
   status "not distinguishable" (no evidence either for or against; this is not "refuted"), and measure the
   margin of distinguishability as the residual of the closest model of the other family against the noise floor.

**How to check it worked:** the number of events in the comparison equals the number of events without the filter; there
is a row for the unconditioned control; the table of differences between candidates is written out; expected
origins equal completed plus excluded, by name; crashes are shown separately from refusals.
