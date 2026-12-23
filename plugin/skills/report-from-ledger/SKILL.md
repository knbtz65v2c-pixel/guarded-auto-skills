---
name: report-from-ledger
description: Build a report with numbers and findings by generating it from a single source — the run ledger or a status file — rather than by retelling. Use when writing a report on an audit, a study or a measurement, when the numbers already sit in artifacts, when several documents describe one result, or when a report for an external reader is needed.
---

# A report generated from the ledger

**When to use:** a report on an audit, study or measurement run; the numbers and findings are already
recorded in a ledger (e.g., `ledger.json`) or in artifacts; one result is described by several files
(report, protocol, JSON); a separate report for an external reader is needed.
Typical requests: write up the audit report; summarize the findings for the report's reader; the numbers in the report disagree with the JSON; generate the report from the ledger; several documents describe one result differently; a report for outside readers without internal names; which risk classes were not searched; keep the report numbers in sync with the status

**When not to use:** when there is no run ledger and the numbers were obtained directly in this turn; a
draft for yourself that nobody will read.

**Steps:**
1. The report is a file before any prose in the chat. Its path is the first line of the reply. Where your
   tooling has a function that closes the run ledger and writes the report, the report is written by that
   function from the ledger; a version you edit by hand must pass the report check (step 4).
2. Keep the final numbers in one file (e.g., `status.json`) assembled from the artifacts.
   Generate text containing numbers between `<!-- AUTO:name -->` and `<!-- /AUTO:name -->`. Do not
   write a check that searches free text for correct numbers.
3. Numbers only inside auto-blocks; do not keep a hand-made table next to an auto-block; in the text,
   use references. Escape separators in cells (a pipe splits a markdown cell).
4. The report check (an automatic comparison of the report with the ledger) verifies: blocks are byte-for-byte equal to the generated output; the set of keys equals the
   expected list of keys (missing, extra, duplicate — an error); the ledger's values with three or more digits
   after the point do not appear outside blocks; there are no false general conclusions outside marked
   quotations; the status is rebuilt from the artifacts.
5. The script that generates the blocks refuses with the file name rather than silently fixing things: an artifact is missing;
   the file is there but parsing is empty; an orphaned marker; two pairs of markers with the same name.
6. Do not retell findings — quote the ledger's own text for each finding (what is claimed and what failed); your own text is only
   connective. Carry a reviewer's caveat over verbatim, on a par with the line address.
7. Mark your own grouping or reordering as yours. Priority goes in the scale in which it is stored in the
   ledger; different sources (declared severity, priority assigned at triage) go in different columns.
8. Each risk class appears in the table in one of five states: presence shown · noticed, not
   reproduced · absence proven · searched, absence not proven · not searched. "Absence proven" only on
   an absence-proof record (scope, coverage method, witness) accepted by an independent reviewer. The
   report prints three sections: absence proven · searched and not proven · not searched. A class with no
   findings does not disappear from the report.
9. The external report is generated from the same ledger by a separate program that writes the report for the external reader, without
   internal tool names, modules and functions, paths and cost. Collect internal names from your tooling's source tree
   and the run metadata; search by whole word, ignore names shorter than three characters; replace paths
   before names. Check it with a separate external-report check that searches the finished text for
   internal names and paths.
10. Before handing over, ask of the text: has "the specification does not define" turned into "the system
    is unsafe"? That is legitimate only if the guarantee was promised or the missing definition makes an
    existing invariant impossible to satisfy.
11. Test the report check with mutations: a mutation reproduces the original defect, not a neighbouring one;
    after a major rework of the check, run the old mutations too.
12. A second look at the report text comes from someone who did not take part in the run; the reviewers
    who produced or triaged the findings do not replace it. Self-checking does not replace an independent check: a blind spot is
    not visible to the same thinking that created it — use a separate subagent given the report without
    the author's reasoning about the process, or a standard review.

**How to check it worked:** the report file exists, its path is in the first line of the reply; the
report check is green on a clean report and red on each substitution — a number in an auto-block, a
number outside a block, a deleted artifact, a broken marker, a risk class moved into "absence proven" by a
text edit.
