---
name: claude-md-hygiene
description: Check an edit to CLAUDE.md for divergence from reality — hard-coded numbers, facts instead of links, dead paths, rules with no enforcer. Use on any request to write or add a rule, protocol or property to CLAUDE.md, and when integrating a module, field or new object.
---

# CLAUDE.md hygiene on edits and integration

**When to use:** an edit to any `CLAUDE.md`; integration — a new module in the system, a new
record field, a new object, a new entity; writing a rule or a "closed" property into CLAUDE.md.
The rules themselves: no hard-coded numbers — link to the source of truth (a number goes stale at
the first change, a link does not); rules separate from facts — CLAUDE.md holds protocols,
prohibitions and links, facts live in code; every path in the file must exist; delete dead
sections; do not describe the structure of frequently changing directories — describe the
protocol; after integrating a module, field or entity, ask the user as the last step whether it is
time to update CLAUDE.md, and do not edit it silently. Below is the order of actions.
Typical requests: add this rule to CLAUDE.md; update CLAUDE.md after the new module; CLAUDE.md points to a path that no longer exists; stale count of objects in the instructions; remove the outdated section about the old version; is this rule actually enforced by code; record in the instructions that the item is closed

**When not to use:** an edit to ordinary project documentation (README, report, run description); a write to memory — it has its own format.

**Steps:**
1. First check the property the edit establishes (test, run), and only then write about it in
   CLAUDE.md — not together with the intention.
2. For each rule in the edit, answer: what code will fail or change behaviour if the rule is
   broken (for a rule that code does not enforce — style, tone, language, order of work — what
   check will show the violation without guesswork). No answer — the rule is not in force; do not
   record it as fulfilled.
3. Go through the text of the edit: for each number, determine whether it has a source of truth
   outside the text — a place in code or data where the number comes from. If it does, replace the
   number with a link to that source (patterns: "N objects" → "all objects of the file that
   lists them, minus the list of exclusions"; "M fields" → "all fields of the constant
   that lists them"). If it does not, the number is itself the rule's norm (a threshold of style, format,
   size) and there is nothing to link to: keep the number and name next to it the check that will
   show a violation of the norm without guesswork.
4. Remove facts (number of objects, list of fields, structure of working directories) from
   CLAUDE.md and leave a link to the place where they live in code; the structure of a research or
   experiments directory — as a link to its own index; CLAUDE.md keeps only the protocol.
5. Run `ls` on every path mentioned in the file.
6. Delete dead sections — e.g., a section about a frozen old version.
7. When integrating, the last step is to ask the user whether to update CLAUDE.md; do not edit it
   silently.

**How to check it worked:** the edit has no numbers that go stale when code changes; `ls` on all
paths in the file gives no "No such file"; every rule has its enforcing code named (for a rule that
code does not enforce — the violation check); every property recorded as fulfilled has a run
before the edit's commit.
