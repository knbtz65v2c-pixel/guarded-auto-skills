---
name: detection-report
description: Build the guarded-auto-skills detection report - a read-only summary, without any model call, of the commands the guard blocked, the reminders it gave and the guard's own health, as one queue of probable errors where every unavailable source is shown as unknown with its reason. Use when the user asks what the guard caught, for a guard or detection report, or whether the guard is working. Do not use to review code, to run tests, or to change any guard setting.
disable-model-invocation: true
allowed-tools: Bash(sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh" report *)
---

# guarded-auto-skills detection report

**When to use:** the user asks what the guard caught, for a guard or detection report, or whether the guard is working.
Typical requests: what did the guard block today; show the blocked commands; which reminders were shown; is the guard hook alive; summary of guard hits; list of probable errors it caught; guard health status; why is a source unknown in the report

Run exactly this command once (the plugin's launcher starts the report with Python 3.11 or newer); it only reads
the plugin's own data directory and writes one new file under `reports/` in it:

```bash
sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh" report --data "${CLAUDE_PLUGIN_DATA}"
```

If the user asks to see the report without saving it, add `--stdout`.

Then tell the user, from the printed summary and nothing else:

1. **Probable errors** — how many rows, and whether the queue is complete (`total` is a number) or not
   (`total: null`, with the names in `unknown_sources`).
2. Which sources are unknown — the `unknown_sources` list: `source`, `unknown_kind` and its `reason_note`, one
   line each. An unknown source means "could not be read here", never "nothing found"; do not turn it into zero.
3. The name of the written file (`written`).

Do not add conclusions about the user's work, do not call the rows confirmed errors, and do not run any other
command for this request.
