---
name: proxy-success-check
description: Check that success is measured on the subject itself, not on a convenient proxy, and that an acceptance rule does not improve when you stop looking. Use before reporting done or works on the strength of a flag, a field or a green test, and when writing an acceptance condition on precision, cost per finding or number of runs.
---

# Success measured on the subject, not on a proxy

**When to use:** a "done / works / updated" report rests on a flag, the presence of a field, a checkbox,
a green test; an acceptance condition for a change is being written on a quality metric (precision,
share confirmed, cost per finding, number of runs).
Typical requests: the flag says done, is it really done; the test is green, so it works; status OK but the data looks stale; the field exists but is it actually filled; acceptance criterion based on precision; cost per finding went down; fewer launches means better; would the assertion still pass if the logic were switched off

**When not to use:** when the subject is measured directly and no intermediate proxy is needed; choosing
which subject to measure.

**Steps — the success signal:**
1. Name the subject of the claim in words. "The data is loaded" and "the fields the decision depends on
   are loaded" are different claims; the second does not follow from the first.
2. Ask: what exactly would become false if the subject were absent? If the answer is "nothing", the wrong
   signal was chosen; look for a signal that changes when the subject is absent.
3. Measure and show different axes separately: freshness and completeness, presence and health, a run and
   an implementation. Do not collapse them into one common `OK` — it hides the axis that broke.
4. Design the verification intervention so that it breaks the USE of the result by whoever consumes it
   for its purpose, not the presence of the result's carrier (function, field, signature): after the
   intervention the success signal must stop confirming. A green test is not a correct mechanism: ask
   whether the check would still pass if exactly the logic it was written for were switched off.
5. Cumulative series: the subject is the increments; fix a gap by rebuilding, not by repeating the
   request (if the source does not return the past, mark the gap as a gap, do not fill it).

**Steps — the acceptance rule:**
6. Attack the rule with the question: would this quantity improve if you simply stopped looking?
   - precision — rises if you throw away everything doubtful;
   - cost per finding — falls if you find many small things instead of important ones;
   - number of runs — falls if you do not run what could have found something.
7. Add to every acceptance condition the requirement: the sum of confirmed findings, each weighted by the harm it causes, did not fall (where there
   are no findings — the quantity the search is for: coverage of correct items or the weighted cost of
   errors).
8. Compute cost as two separate numbers — per finding and per unit of damage (where there are no
   findings — per unit of the quantity from step 7).
9. Do not treat a reduction in the number of runs as grounds for acceptance by itself.
10. Run the rule on the set "everything thrown away except one correct finding" (where there are no
    findings — except one correct answer) — the rule must refuse.

**How to check it worked:** every success signal has a recorded answer to the step 2 question, and it is
not "nothing"; breaking how the result is used (step 4) makes the check fail; the acceptance rule refuses on the set from
step 10.
