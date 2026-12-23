---
name: claude-code-hook-guard
description: Write and verify a Claude Code safeguard hook that fires at the right moment, does not stay silent on the real case and does not block the user's message by mistake. Use when a rule is made mechanical through a Stop, SessionStart or UserPromptSubmit hook, and when writing or fixing such a hook and its tests.
---

# Claude Code safeguard hook

**When to use:** a rule must not depend on whether the model remembers it, and it is being moved
into a hook; a `Stop`, `SessionStart` or `UserPromptSubmit` hook is being written, fixed or checked. A worked
example with the decisions explained is the README next to the project's hooks (step 9), if the project has one.
Typical requests: my hook does not fire; the hook blocked my prompt; exit code 2 swallowed the message; hook in settings.json not picked up; inject a reminder via additionalContext; last_assistant_message is empty; the hook firing log gets overwritten; onFailure block or exit 0; write tests for the hook

**When not to use:** a rule carried out by a person, not by the machine; an ordinary function that does not act as a safeguard.

**Steps:**
1. Confirm the event schema and payload fields from the documentation
   (`https://code.claude.com/docs/en/hooks.md`, `.../hooks-guide.md`), via the `claude-code-guide`
   agent if available; do not guess. What is not in the payload (for example, the model) the hook
   cannot supply — it can only remind to ask.
2. Choose the event by the moment of the rule: a new task arrives as a message — `UserPromptSubmit`
   (on every message, no matcher); session start, resume, `/clear`, context compaction —
   `SessionStart`; the text that closes a turn — `Stop`.
3. A judgement rule should warn, not block. Exit code 2 blocks: on `UserPromptSubmit` it refuses to
   process the current prompt, on `Stop` it does not let the turn finish. A block does not delete the text:
   the prompt can stay in the session transcript and prompt history, and by default the block message
   ends with the original prompt; `suppressOriginalPrompt` (inside `hookSpecificOutput`) changes only what the block message shows, not
   what is stored.
4. In the response, `hookSpecificOutput.hookEventName` is echoed from the payload, not hard-coded.
5. For an advisory reminder that must never block the user, end the command in settings with
   `|| exit 0`: `python3` on a non-existent file gives exit 2 before any guard inside the script runs.
   For a mandatory policy gate, do not swallow failures with such a wrapper: keep its deny/exit code and
   check how the installed version treats a crash or timeout — on most events the action proceeds by
   default when a hook fails; `"onFailure": "block"` (Claude Code 2.1.295 or later for command/http hooks, 2.1.328 for
   `mcp_tool` hooks) makes a failure block instead. Choose it by the hook's contract, not by default. Do
   not build the script path with `git rev-parse --show-toplevel` if there is a nested repository inside.
6. For `Stop`, take the final text of the turn from `last_assistant_message`: the transcript is
   written asynchronously and may not contain the current turn.
7. If the hook reads the transcript, do not count `type: "user"` records with `tool_result` as
   user messages.
8. Suppression (demo, internal work) — only with an explicit tag like `[demo]`, not by parsing
   natural language.
9. Explanations of decisions go into a separate README, not into a comment key (`$comment`) in
   `settings.json`. Links in injected text point only to what can be read from the folder where
   the text will end up.
10. The firing log is a file on the version-control ignore list (in git — `.gitignore`), its path
    can be overridden by an environment variable, and it is appended to, not overwritten.
11. Tests (general rule: a green test is not a correct mechanism — assert the cause (violation
    code, text, branch), not a count, and ask whether the test would fire if exactly the logic it
    is written for were switched off; a test must not write to live state — log paths are
    overridden, the temporary file is set before the module is imported, and the test separately
    asserts that the live file did not change; a property test without an independent reference
    only checks the function against itself — attach a hard-coded table of boundary expectations;
    an item is closed by a checked property, not by the fact of an edit):
    - synthetic scenarios and a real transcript — no false firing;
    - input only of the kind that occurs in real use (the turn is not yet written to the transcript);
    - the check catches breakage: old versions of the hook from git, at pinned hashes, are actually
      executed and must fail on the same table;
    - the "live log untouched" check sits in `finally` and is verified by deliberately breaking it (the check must then fail);
    - "appended, not overwritten" — not by line count;
    - concurrency — the test itself holds the file lock and watches whether the hook waits; not a
      volley of processes.
12. Manual run: synthetic event JSON on stdin → a valid value in the output field that the event's
    schema reserves for the hook's result (for an event that adds context —
    `hookSpecificOutput.additionalContext`; for an event that decides the fate of the turn — the
    decision field with a reason), exit code 0.
13. The config in `settings.local.json` is not in git — write down how to recreate it; the script
    goes into git.
14. After changing the config, confirm that the installed version actually applied it: hook changes in
    settings files are normally picked up by a file watcher, otherwise a new session is needed. Then check
    a real event and its entry in the firing log: a saved settings file alone does not prove activation.
15. An independent subagent reviews the hook's code without the author's own reasoning about how
    it was written (a blind spot is not visible to the same thinking that created it); confirm its
    findings by hand before fixing; repeat the pass on the already "fixed" code.

**How to check it worked:** the manual run gives exit 0 and JSON with the event that came in; the
old version from git fails the test table; the test turns red if it writes to the live log; after
the config is applied (file watcher or a new session) an entry appears in the firing log for a real event.
