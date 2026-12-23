---
name: unexplained-red-run
description: Make an unexplained red run investigable — save the full output of the failed stage to disk and verify this by sabotage. Use when a check or CI went red once while reruns are green, a test is flaky, a failure does not reproduce and its output was not saved.
---

# An unexplained red run

**When to use:** a check went red once, reruns and a direct launch are green; the output of that run was
not saved; the cause is not visible.
Typical requests: CI failed once and passes on retry; intermittent test failure; the build was red but I can't reproduce it; heisenbug in the pipeline; it's probably a race condition; the failed job's log is gone; it only breaks inside the batch run; capture the full output of failing steps to disk.

**When not to use:** when the failure always reproduces and its output is saved — the cause is sought
from it; a green run.

**Steps:**
1. Do not name a cause without an experiment. Do not use phrasings like "probably a race", "must be
   load", "random" — they close an open question.
2. Test a plausible hypothesis with a direct experiment, not by reasoning. If it is not confirmed, record
   the cause as not established.
3. Change observability: every stage of the check that ends in failure saves its FULL output to disk and
   names the path in the report. The first lines in the console do not replace this — they lack the
   failed case and the state of the environment.
4. Verify by deliberately breaking it: plant a failing check and make sure the path to the saved output appeared in the
   report.

**How to check it worked:** on the planted failing check the report names a path, the file at that path
exists and contains the full output of the failed stage.
