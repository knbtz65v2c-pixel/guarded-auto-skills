---
name: threshold-from-method
description: Derive a number for acceptance or stopping (a done threshold, an allowed residual, a false-positive limit, a number of observations) from the established method for that kind of quantity and from rules already accepted in the work, instead of asking a person for it. Use when finishing work, stopping a loop, accepting an instrument or defining done needs a number and you are tempted to ask which number to take.
---

# A threshold from the established method, not from a question

**When to use:** acceptance, stopping a loop or a "done" criterion needs a number — a proportion
threshold, an allowed residual, a false-positive limit, a minimum number of observations — and the
task statement does not give it.
Typical requests: what cutoff should I use; which threshold counts as done; how many observations are enough; when do we stop hunting for defects; acceptable false-alarm rate for this detector; pick a stopping criterion for the loop; should I ask what tolerance to set; how many undiscovered bugs may remain; derive the acceptance level instead of guessing it.

**When not to use:** a choice that follows neither from the established methods nor from the
accepted rules — values, priority, money, destructive actions (a person decides these); a number
already given in the task statement.

**Steps:**

1. Name the subtask that needs the number separately from the others and find the method
   established for that kind of quantity: residual of what has not been found — capture–recapture
   and reliability-growth models; a proportion — the Wilson interval; instrument noise — a negative
   control already present in the data; minimum number of observations — the interval width at the
   extreme outcome.
2. Find the acceptance rule already adopted in this same work (e.g., one fixed lower bound on power
   and one fixed upper bound on the false-positive rate, applied to every instrument) and apply that rule, not a new one.
3. Derive the number, write the derivation (method, input, result) into the preregistration or the
   plan before the run, and report it in one line.
4. Check the counting unit and the stage: the number is computed over the objects and at the stage
   where the decision based on it will be made (e.g., distinct defect locations rather than individual reports of them; after filtering, not before).
5. Deriving the number is a significant result: before relying on it, get an independent check, as
   for code — a second look that does not share the author's reasoning (a separate subagent given
   the derivation without the author's account of the process, or a standard review).
6. Ask a person only what does not follow from the established methods and the accepted rules.
7. Search every place where the project's accepted methods are written, not just one.

**How to check it worked:** for every threshold, the preregistration or plan records the method,
the input and the result; the question "which number?" did not go to a person when the answer
followed from the established method; the derivation passed an independent check before anyone
relied on it.
