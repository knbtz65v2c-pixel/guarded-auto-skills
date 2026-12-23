---
name: surviving-mutant-diagnosis
description: Diagnose a surviving mutant before any edit — dead code, an equivalent mutation, a blind test, or an earlier check that masks the property. Use when a mutation run shows a surviving mutant even though a test for that property exists and is green.
---

# Diagnosing a surviving mutant

**When to use:** a mutation run shows a surviving mutant; a test for this property exists and is green;
you feel like adding a test right away.
Typical requests: a mutant survived although the test passes; the mutation report lists survivors; why is this mutant still alive; write a test to kill the survivor; equivalent mutant or blind test; the mutated branch is never reached; an earlier checksum check masks the mutation; the mutation did not apply or changed nothing; mutation score stuck below target.

**When not to use:** when the mutant is killed; an ordinary test failure unrelated to mutation. Nor fiction, biology, genetics or medicine.

**Steps:**
1. Do not edit anything and do not add a test until the survivor has a diagnosis: dead code, an
   unreachable place, a blind test (coverage gap), an equivalent mutant, a real defect in the code.
2. Reachability: switch off the changed branch and compare the result on real data (for a new module
   with no working call chain and no real data — on an input built from the declared contract of that
   place). If it matches, the code is dead (the branch is masked by an earlier check; if real data does
   not touch the branch only because its condition is rare — a disk failure — compare on an input with
   the failure injected): delete the branch rather than pin it with a test. If the mutated place is one
   the working call chain never calls (for a new module with no chain — one that no input allowed by the
   contract reaches), fix reachability, not the test.
3. Point of divergence: at which step do the mutant and the original diverge, and does the test observe
   exactly that step? If the failure happens before the point of divergence, the test is looking in the
   wrong place — rewrite it for the declared mechanism.
4. What fails first: if the substitution is caught by an earlier check (digest, manifest), bring the
   forgery to a consistent state — recompute all digests and fields that are caught earlier — and call
   the function under test directly.
5. Overlapping branches: if the same case is caught by a neighbouring branch, show the overlap and kill
   it with a compound mutation that switches off both.
6. Two guards on one condition, one after the other: measure each separately, disabling the rest. If the
   second is strictly stronger, delete the duplicate. If both are needed and answer different questions,
   assert not the mere fact of refusal but the sign of refusal that shows which guard fired (reason text,
   error code, result field; for refusal via an exception —
   `assertIn("already closed", str(ctx.exception))` instead of a bare `assertRaises`). Separate the two
   lines of defence by subject so that each is checked by its own test.
7. Distinguishing input: if one is found, the test was blind — strengthen the property; if none is found
   after an honest attempt, it is an equivalent mutant — put it up for review with a written
   justification.
8. A mutation that cannot be applied or changes nothing is a diagnosis of the mutation specification;
   such a mutation must fail the run.
9. Forbidden: weakening thresholds, writing checks on the source text, recording "the test is blind"
   without steps 2–7.

**How to check it worked:** each survivor has exactly one diagnosis recorded with evidence — a comparison
on real data (dead code), a killed compound mutation (overlap), a distinguishing input on which the test
goes red (blind test), a justification (equivalent); after the fix the target mutant is killed by an
assertion that fired.
