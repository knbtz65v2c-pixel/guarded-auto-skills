---
name: test-proves-property
description: Check that a test or guard proves the declared property rather than going green for another reason. Use when writing a test, a property-based test, a guard or a refusal check, before saying tests pass or the item is closed, and when investigating a falsely green test.
---

# A test that proves the declared property

**When to use:** a test, property-based test, guard or refusal check is being written; an item is about
to be declared closed; a test is green, but what exactly it proves has not been established.
Typical requests: does this test actually check anything; the test still passes with the fix reverted; assertRaises passes on the wrong exception; the assertion on a count is green for the wrong reason; the property-based test compares the function with itself; would this test catch the bug; prove the guard fires on the broken version; all() over an empty list passes vacuously; mark the item done since the tests are green.

Four ways a green test deceives:
1. An assertion on a counter passes for any reason that produces the required count. Assert the cause —
   violation code, text, branch. Ask: would the test fire if you switched off exactly the logic it was
   written for?
2. The test writes to live state. Log paths must be overridable; the test sets a temporary file before
   the module is imported and separately asserts that the live file did not change.
3. A property-based test without an independent oracle checks the function against itself — that is
   consistency, not correctness. Attach a hard-coded table of boundary expectations to every sweep.
4. "Item closed" because an edit was made, not because the property was checked. Before saying
   "closed", state the property in one sentence and check it at the boundaries, including untouched ones.

Isolating a test from live files — skill `test-isolation-from-live-state`.

**When not to use:** running an existing suite where no new tests were written; deciding which test to
write next. Nor real estate, houses, foundations or home inspections.

**Steps:**
1. State the property in one sentence. Find the code that enforces the rule without the test: if there
   is no such code — the rule lives only in the test or in prose — the rule is not implemented; first
   move it into executable code. Judge by the presence of enforcing code, not by what the change touched:
   when the rule is introduced by this same work, a change that touched only test files (by the marker
   accepted in the suite — e.g., the `test_` prefix) is a sign that no enforcing code appeared; when the
   test is written for behavior that already works, what the change touched says nothing about whether
   the rule is implemented.
2. Assert the cause, not a counter: violation code, text, branch. If the scenario can produce the
   required count by another path, rule that path out by how the input is built.
3. Check a refusal with three branches: diagnosis (`except ValueError` and a message fragment that only
   this guard produces), crash (any other exception — `self.fail`), silence (`else` — `self.fail`). A bare
   `assertRaises` checks the type, not the cause.
4. Before checking for emptiness, build a case where the counted thing is certainly present and make sure
   it is counted. `all(...)` over the output is true for an empty list — compare the full list of events
   with all fields.
5. The oracle is independent: attach a hard-coded table of boundary expectations to a sweep; the oracle
   does not call functions of the module under test. Label a sweep where the expectation is computed by
   the same function "consistency". Check a pinned manifest against data (file name → hash, parameter →
   value) by exact matching, not by substring search.
6. Check what is actually fed in and read: the producer's output, not the raw material in the file; the
   real consumer's format, not your own. Run the test on a version of the object where the property is
   violated (the previous version before the edit; if the property held even before the test — a
   deliberately broken variant) — it must fail.
7. Dependency substitution: a stub that is guaranteed to fail must turn the test red; for an import inside
   a function, substitute in the registry of loaded modules the import takes from (in Python —
   `sys.modules[...]`). Look at the result (what was written, what was returned), not at the absence of
   an exception.
8. A property about a file's state does not check the function — run the function separately on
   synthetic records. Hash check under idempotent writing: the first file must differ from the generated
   output beforehand. A check that swallows exceptions (`try/except … continue`) repeats the defect under
   test — run the real parsing on forged data in a temporary directory and a control on clean data.
9. A grid of inputs instead of a single point (periods, phases, amplitudes, parameters, scale jumps).
10. A guard must tell healthy from broken: not fire on correct operation (show an expected divergence
    separately and call it expected) and not pass by construction (a table checked against its own
    slice). A guard for accumulation or writing is a precondition of that operation, not a separate test.
    A protective branch with no reachable input is not protection but a comment: prove reachability with
    a test (by sweeping inputs) or name the branch outright as insurance against a future edit and check
    that it is in place.
11. A mutation for each new property: it reproduces the violation the property forbids at full
    strength (if there was an original defect — exactly that one, not a weakened one); it changes the
    source text, not fields of a finished result; it prints the fact that it was applied. For an assertion
    about order, randomness or a hash, compute the probability with which the mutant passes it and take an
    input where that probability is negligible (20 elements — 1/20!), plus an explicit expected value. Do
    not rerun a survivor in an unchanged module until it goes green.
12. After adding a new layer of checks, ask of each old one what happens if it alone is removed. Measure
    two guards on one condition separately; delete the duplicate or assert the reason text.
13. Only after steps 1–12 — "closed"; edit CLAUDE.md only after the property is
    verified.

**How to check it worked:** a mutation reproducing the original defect turns the test red with an
assertion that fired with the reason text; a stub guaranteed to fail turns the test red; the test fails
on the old code; the "counted thing is present" case is counted.
