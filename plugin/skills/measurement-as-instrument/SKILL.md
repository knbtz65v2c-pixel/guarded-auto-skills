---
name: measurement-as-instrument
description: Turn a measurement into an instrument in the project's toolkit — refusal on an unknown target, per-target breakdown, non-zero exit code on an empty run. Use when writing a measurement, sweep or per-target run script whose number will go into a report, or when the same number came out for different inputs.
---

# A measurement as an instrument, not a one-off script

**When to use:** you need a measurement whose number will go into a report or will be needed a
second time; the script takes a target (module, file, test suite); the result looks implausible or
came out the same for different inputs.
Typical requests: write a sweep script over all modules; the score is identical for every target; the measurement ignored my argument; the script silently fell back to a default target; it executed zero cases but exited with success; break the results down per module; an unknown target name was accepted; the number looks too good to be true

The general order is: distinguishing question (two hypotheses and a quantity that differs between
them; the expected values under both are written down before computing) → calibration on planted
cases with a known answer (power — does it find what was planted; false alarm — does it stay quiet
where there is nothing) → data; if calibration fails, report "not measurable" with the reason as a
number. Every finding carries a witness — the command, the input and the output (step 8).

**When not to use:** a one-off question such as "how many lines are in the file" whose answer goes nowhere; the choice of what exactly to measure. Nor tailoring, body sizes, rooms or furniture.

**Steps:**

1. Write a measurement whose number will go into a report, or that is needed a second time, into
   the project's own tooling next to its tests, not into a scratch directory.
2. Take the target only from an explicit table of known targets. An unknown target means a refusal
   that lists the known ones, with no fallback to a default.
3. Check with grep on the argument's name that it is actually read (`sys.argv`) and does not slip
   past a hardcoded list.
4. Print the result broken down by target — a total counter hides that there was only one target.
5. Zero executed means a non-zero exit code; "executed 0, returned 0" is not a result. Print
   separately: gave an answer, gave no answer (e.g., a surviving mutant), not counted.
6. Obtain lists (suites, number of cases) by importing the modules (if the target is not a
   Python module — from its structured inventory), not by searching the text; a module without the
   expected declaration means a refusal by name, not a zero in the row.
7. Launch from Python with an argument list, without a shell (a measurement in another language —
   with that language's means of starting a process from an argument list): paths may contain
   spaces. No pipelines with `tail`/`head` on a measurement — the exit code and the trace are kept
   in full.
8. Every finding is a record with a witness command; free text does not fix a finding.
9. The same number for different inputs, or an implausible number — before reporting, check the
   instrument: which object did it actually measure.

**How to check it worked:** a run with an unknown target gives a refusal listing the known ones; a
run that executed nothing returns exit code 1; two different inputs give different rows in the
per-target breakdown.
