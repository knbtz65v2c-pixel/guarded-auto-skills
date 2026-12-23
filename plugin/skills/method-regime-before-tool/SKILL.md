---
name: method-regime-before-tool
description: Choose a method by the regime of the case, not by familiarity; before a statistical filter, ask whether a direct check exists. Use when comparing methods, applying a multiple-comparison correction or a confidence threshold, or weeding out false findings or review comments by their count, when a finding can be checked by reproducing it.
---

# The regime of the case before choosing a method

**When to use:** a method is being chosen or compared; you want to declare one method better than
another or discard the "loser"; a statistical filter, a multiple-comparison correction or a
confidence threshold is applied to a set of cases. General rule: before choosing a method, name the
subtask and find the method established for that kind of question (reference works, standard
literature), rather than taking a method because the tool is at hand; one method per subtask, named
before the run; different parts of a task may require different methods.
Typical requests: which method fits this case better; Bonferroni or FDR here; the method lost on average, should we drop it; exact test or chi-square; filter review comments by a confidence score; too many false positives, put a threshold on them; one curve across all objects looks like a mixture; can this finding simply be reproduced instead

**When not to use:** a method declared in advance in the measurement plan — changing it after looking at the data is forbidden; the question of how to implement a method already chosen. Nor workouts, diets, medication schedules or household equipment.

**Steps:**

1. Name the question that needs an answer for the specific case, not for averaged data.
2. Find the number or criterion that tells which regime the case is in (neutral example — expected
   cell counts in a contingency table: below about 5, an exact test; above, the chi-square
   approximation; near the boundary value of a regime criterion the methods of both regimes can be
   inaccurate). The regime may differ between parts of one system: a single curve across all
   objects can be a mixture of two or three regimes.
3. Take the method of that regime. Arrange tools by questions (a table "tool → which question it
   answers"), not by rank; do not discard a method that "lost" on averaged data — it answers its own
   question.
4. If a method did not hold up, do not move on to the next one; first check whether it was applied
   in its own regime.
5. Before a statistical filter, ask: can each case be checked directly (does the run reproduce it or
   not)? If yes, the filter is not needed — it replaces knowledge with an estimate.
   When labelling findings (e.g., a reference set for calibrating an automated reviewer), a finding counts as a defect
   only if a harm scenario has been built — a concrete input and a concrete wrong result that someone
   will receive; a reproduced mechanism is not enough. "No harm" — only after a failed attempt to
   build a scenario; a single harmless example does not prove it.
6. If a filter is still needed, check its assumptions: cases fire at random, probabilities are
   measured rather than assigned by judgement, cases are independent.
7. Change the set of material and compare the output: the same result on different sets means the
   arithmetic decides, not the check (when choosing a method by a regime criterion — compare sets
   from different regimes: the same choice within one regime is legitimate).

**How to check it worked:** a regime criterion with a number is recorded for the case; the method is
taken from that regime; when a direct check is available, there is no statistical filter in the
pipeline; the output changes when the set changes (for a regime-based choice — when the regime
changes).
