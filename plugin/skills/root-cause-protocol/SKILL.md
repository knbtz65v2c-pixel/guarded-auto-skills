---
name: root-cause-protocol
description: The protocol to complete before saying "the cause is found" — counterfactual by intervention, two competitors, the mechanism that should have prevented the failure, a check against project notes. Use when analysing a failure, a silent script, missing data or an effect in research, and before reporting "the cause is …" or "the source is to blame".
---

# Root cause protocol

**When to use:** a failure, incident, symptom or effect is being analysed — in code, data,
infrastructure, research or your own actions; a report "the cause is …", "the source is to blame",
"the API has no endpoint" is being prepared.
Typical requests: why did it break; find the root cause; the script stopped writing output without any error; data went missing overnight; I think the API is to blame; the source did not deliver; postmortem of the incident; the effect disappeared and nobody knows why

**When not to use:** when the cause is already established by intervention and reproduced — the protocol is complete; choosing how to fix it.

**Steps:**
1. **Prior knowledge before action.** What is already recorded about this subsystem in project
   notes, issue history and documents.
2. **Counterfactual by intervention.** If I remove the cause, will the symptom disappear? Show it by
   reproduction, isolation, rollback or a causal re-run. If it cannot be shown, call it a
   "hypothesis".
3. **Competitors.** Name at least two other mechanisms for the same symptom and check each one — in
   diagnosing code, infrastructure and your own actions just as in research.
4. **Responsibility is an edge, not a node.** Not "is the process alive, does the file exist", but
   which mechanism should have prevented this state and why it did not work (for an effect in
   research — which control, filter or normalisation should have removed it). As a guard against
   the failure, check not that the file exists but that the value reaches every named reader.
5. **An external cause** ("the source did not deliver") is accepted only with a run that shows it.
   Check every link on the path from the source to the reader: is there one that swallows its own
   failure and passes an empty value on instead of an error signal (in code — `except: pass` or
   `except: x = None`; in a manual process — a step where an omission is not recorded): an empty
   result and "the source did not deliver" are indistinguishable from outside.
6. **Stopping criterion** — the alternatives are excluded, not that an explanation is found. A
   sufficient explanation (the symptom follows from it) is not yet a cause (without it there would
   be no symptom).
7. **A second pass over the whole chain from cause to result:** look for comparisons against a
   definition or threshold that changed along the way.
8. **Report.** Without steps 2–4 completed — the word "hypothesis", not "cause".

**How to check it worked:** the named cause has an intervention after which the symptom disappeared
or was reproduced; two or more competitors are listed with the outcome of their check; the mechanism
that should have prevented the state is named, and why it stayed silent.
