---
name: downgrade-verdict-check
description: Check a verdict of "does not work / refuted / no effect / nothing proven" and any downgrade of your own result before recording it or answering. Use after an audit of a method or finding that ends in a rollback or shadow-only status, and when asked what good has actually been proven or why everything comes down to zero.
---

# Checking a downgrading verdict

**When to use:** a conclusion about a method, rule or finding sounds like "downgrading the status", "only shadow",
"not confirmed", "this is beta", "neutralize", "roll back", "does not work", "no effect"; self-criticism or a
downgrade of your own earlier result.
Typical requests: the method failed the test, drop it?; the method stopped working; should I kill this rule; the advantage disappeared on the new window; my earlier finding was wrong after all; pooled correlation came out negative; it is just noise, isn't it; move the feature to shadow mode; the sign flipped between periods

Here "shadow" ("only shadow", "shadow-only", "shadow mode") means the method keeps running and its output is recorded, but nothing acts on it; "beta" means experimental; "neutralize" means switch it off.

**When not to use:** on a first measurement, where there is no verdict yet; on a "works, done" claim — the
reverse case is checked with the `proxy-success-check` skill.

**Steps:**
1. **Stop. The area.** Was it judged by an average over all states, including those you yourself recognized as
   outside the area of applicability? Recompute inside the area. Check a regime effect out of sample only on
   observations of the same regime, with the regime defined on in-sample data; few or no observations of the
   regime in a fold → "not tested", not a failure. Assign the result's status (on the project's accepted status
   scale, if it has one) by the result inside the area, not by the average over the whole set.
2. **Defect found → fix it and re-evaluate**, rather than rolling back the whole scheme.
3. **A pooled result of zero or below is a signature, not a sentence.** Run a battery of detectors: by regime
   (catches a sign flip) · conditional extreme (correlation at |z| > 1) · rank / nonlinear (U-shape) · feature
   interaction.
4. **A rule selected by scanning many combinations** (of parameters, objects or periods) — a selection checked on a fresh window assigns a label rather than killing it:
   "holds" — passed on the old window and holds on the fresh one; "new" — selected on the fresh window only;
   "faded" — passed on the old window, not on the fresh one; "none" — on neither window. Nothing is deleted;
   the label is recomputed each time the scan runs again.
5. **Separate three statements:**
   - "the regularity is wrong" — only from inside the math (a violated assumption, an error in the derivation,
     a wrongly defined quantity);
   - "the tested object did not match the result" — a fact about the window, the composition of objects, the
     event definition, the horizon; it does not transfer to the mechanism;
   - "the instrument does not discriminate" — about the measurement.

   Record a negative result with its frames (window · composition · event definition · horizon · what of the
   math is untouched) and the status "open — evidence accumulating" (unresolved; holds on no window). A sign flip between
   windows triggers diagnostics.
   Separating the statements does not grant the right to act on the result — that stays with the project's
   accepted thresholds and a check on new data collected after the decision. An uncalibrated measurement produces neither confirmation
   nor refutation.
6. **After honestly removing the distortions** (overlap → event level, multiplicity, placebo, a fresh window),
   answer: (a) what survived by objects, periods, subsets with a real n; (b) what the defect points to; (c)
   where this leads next. The wording is "here is the honest base of X", not "X is refuted".
7. **Downgrading your own result** — three questions: does it change even one actual number or decision? does it rest on a
   proof you yourself rejected earlier? was the question already acknowledged as open? Costs nothing and already acknowledged as open → label
   it "disputed / underdetermined", not "downgraded".
8. **Streak counter.** Three or more downgrades in a row point to a skew in your own frame: stop and recheck the
   frame, not the data.
9. Hand the verdict to an independent check: self-checking does not replace it, because a blind spot is not
   visible to the same thinking that created it — use a separate subagent given the material without the
   author's reasoning about the process, or a standard code review. Formulate a narrow result narrowly: "not
   obtained by such-and-such a method" never turns into "does not exist"; do not use "coincidence", "just
   lucky" or "noise" as a final verdict — say instead "a regularity the check has not yet confirmed, cause not
   found".

**How to check it worked:** the verdict has a number from inside the area; a negative one has frames and a
status; a self-downgrade has answers to the three questions; the count of downgrades in the session is named.
