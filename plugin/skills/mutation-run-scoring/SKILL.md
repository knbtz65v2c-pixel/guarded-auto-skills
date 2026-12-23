---
name: mutation-run-scoring
description: Score a mutation run honestly — generated mutations, a separate process per mutant, fresh bytecode, three numbers, a crash is not a kill. Use when running mutation testing, computing the share of killed mutants, or assessing the strength of tests or guards.
---

# Honest scoring of a mutation run

**When to use:** a mutation run to assess the strength of tests or guards; you need to state the share
killed; the result looks perfect ("no survivors", 100%).
Typical requests: compute the mutation score; all mutants killed, 100 percent; how strong are my unit tests really; the mutant crashed with an exception, is that a kill; the mutation was not applied; stale pycache after mutating the source; how many survivors are left; mutation testing of a guard with killed, survived and excluded counts

What counts as a kill and what fails the run: a mutant is killed only by an assertion that fired. An
exception anywhere, including test setup, is a crash: the run went red, but no check did its work. A
mutation that did not apply and an empty denominator fail the run: a green run that checked nothing is
worse than a red one.

**When not to use:** an ordinary test run without mutations; judging how dangerous a found defect is.

**Steps:**
1. Generate mutations by walking the syntax tree by defect class; do not invent them. Do not call a
   number from a battery of your own mutations coverage.
2. A mutation's address is the ordinal of the node among identical nodes, counted by the same
   (depth-first) walk that performs the replacement. A subtree hash without position will not do:
   identical nodes share an address.
3. A mutation is an edit to the source text that changes the computation path, not to fields of a
   finished result. The mutation prints the fact that it was applied; a mutation that did not change the
   text or could not be applied fails the run.
4. The code that loads a mutant reads the text of the mutated source and builds the executable unit itself, bypassing the
   compiled-code cache (in Python: read the file and `compile`/`exec` into a new module):
   ```python
   m = types.ModuleType(name); m.__file__ = str(path)
   exec(compile(Path(path).read_text(encoding="utf-8"), str(path), "exec"), m.__dict__)
   ```
   Some Python builds keep bytecode outside the source tree (check `sys.pycache_prefix`); then `rm -rf __pycache__`,
   `sys.dont_write_bytecode`, `importlib.invalidate_caches()`, `spec_from_file_location` do not help.
5. Run each mutant in a separate process: otherwise `os._exit`, a hang, and a file written by the
   mutant cannot be told apart. `sys.exit` does not count as the process dying — `unittest` intercepts it.
6. Assign the mutant a target test, not the whole suite.
7. Separate the outcomes: killed — only an assertion that fired; an exception outside an assertion or in
   setup, a nonzero exit code without an assertion — a crash, a separate outcome. Rewrite the target test
   so that the exception becomes a violated property (`try/except` → `check(False)`).
8. Print three numbers: killed, survived, excluded from the count. An empty denominator fails the run. A line that
   was not executed on the unmutated run is a coverage finding, not a survivor.
9. Classify a survivor before any edit — skill `surviving-mutant-diagnosis`. Do not weaken thresholds;
   do not write checks on the source text.
10. Insensitivity of the mutation set itself shows up only by running it (e.g., a tolerance too
    coarse to tell zero from a tiny nonzero value; the place a replacement is aimed at lands in a helper function) — fix the mutation.
11. A red test after the mutation is reverted — first check that the code being executed is the code you
    think (`inspect.getsource` disagrees with the behavior).
12. A fix to the mutation tool or its tests improved the number — check the fix: a correct fix can just as well make the
    number worse, so an improvement alone does not show the fix is right.

**How to check it worked:** the report has three groups with numbers and a nonzero denominator; every
mutation recorded that it was applied; a planted inapplicable mutation fails the run.
