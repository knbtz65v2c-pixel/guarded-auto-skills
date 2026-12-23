---
name: math-before-run
description: Finish the mathematical part before the run — model, assumptions, predicted number, refutation condition, required resolution and controls before the data, outcome recorded in a log of predictions. Use before a computation or experiment on historical data and time series or a deterministic model computation, on "I'll just look at the data", on a negative result.
---

# Mathematical part and prediction before the run

**When to use:** before any research run on data (historical data, time series, any computation); there is an
urge to "go look at the data"; a negative result has been obtained and needs to be read.
Typical requests: let me just look at the data first; what should the experiment show before we compute it; write down the expected effect size and what would refute it; the experiment came out negative, what does it mean; are there enough observations to detect this effect; state the model and its assumptions up front; record the prediction in a log of predictions; the sign flipped between windows

**When not to use:** a mechanical data export with no hypothesis; edits to text or documentation.

**Steps — in writing and before the data** (this comes before calibrating the
measuring instrument, not instead of it):
1. **Model.** Which quantities are linked by which equation or inequality; the method is the one established for
   this kind of question (a reference handbook, standard literature), named before the run, not picked by which
   tool is at hand — one method per subtask; different parts of the task may need different methods.
2. **Assumptions** — each with what checks it (stationarity, independence, finiteness of moments, tail shape,
   jumps, stability of a parameter).
3. **Domain of validity** — where the claim must hold and where it need not; bounds from the model, not from the
   result.
4. **Predicted quantity as a number** — the order of the effect and the time constant (for a quantity without
   time dynamics — the equilibrium value of a static model — without it), not just the sign. Write it down before the
   run in a dated log of predictions (a file is enough), together with the number at which the prediction is refuted.
5. **What would refute the mathematics itself**, and separately — what would only say "the tested case did not
   match": that the subject of the run did not meet the conditions of the claim — the observation window (on
   historical data — composition and period), the set of parameters and initial conditions (in a deterministic
   computation) — rather than the mathematics.
6. **Required resolution** — name what limits, in this run, the distinguishability of the predicted quantity from
   zero, and compare the required margin of distinction with the available one: with random spread it is the
   number of independent events; in a computation without randomness, the precision margin of the computation
   itself (grid step, convergence tolerance, bit width) relative to the predicted quantity. If it is not enough,
   the measurement is marked "not measurable, need N, have M", stating what exactly N and M count, and is not run.
7. **Logic of outcomes:** what each outcome would and would not prove (in both directions); how it could turn out
   to be a tautology or an artifact (normalization, selection, vacuity, double counting); outcome statuses
   confirmed / refuted / no evidence either way / not testable; what must come out on zero and on a planted effect — on data with no effect the
   instrument must not report a finding (false alarm), on a planted effect it must find it (power), and detection
   must grow as the planted effect grows.
8. **The run.** One run tests one prediction; a second run on the same data only after new mathematics. The
   verdict is printed from the numbers; no verdict template is written before the numbers.
9. **Outcome in the log as is:** a defeat as a defeat, not a "refinement"; the overall "confirmed / refuted" tally
   in a visible place.
10. **Negative result.** Do not substitute one of three statements for another: "the regularity is wrong" (proved
    only inside the mathematics — a violated assumption, an error in the derivation, a wrong quantity), "the
    tested case did not match" (a fact about the window; in a deterministic computation — "the subject of the
    computation did not meet the conditions": parameters, initial data), "the instrument does not distinguish"
    (about the measurement). The result carries its frame — window, composition, event definition, horizon (in a
    computation without data — parameters, grid, initial conditions), what in the mathematics is untouched — the
    status "open — evidence still accumulating" and a line "will work when …" from steps 3, 4, 6. A sign flip between windows is a reason
    for diagnosis.
11. A positive result without steps 1–4 is fitting without a cause.

**How to check it worked:** the mathematical document appeared before the script and is longer than it; the
number and the refutation condition are in the log of predictions before the computation; a negative result ends with a line
"will work when …" — if it cannot be written, the mathematical part was not finished.
