---
name: extract-session-transcript
description: Extract the dialogue of a past Claude Code session from its jsonl transcript into readable markdown — messages and replies without tool results or system inserts. Use when you need to save, reread or analyse a past session's conversation, or find the user's messages or data the user pasted.
---

# Extract a Claude Code session dialogue to markdown

**When to use:** you need to save or read the dialogue of a past session; find the user's messages
or data the user pasted; analyse what happened in a session.
Typical requests: what did I say in yesterday's chat; dump the old conversation to a file; recover the text I pasted earlier; read the jsonl log of a previous session; export chat history as markdown; find my messages from an earlier session; strip tool output from the transcript

**When not to use:** the current session, whose dialogue is already in context; extracting data from a project's own data files — that is a different source. Nor a transcript in the everyday sense: academic records, grades, court or interview minutes.

**Steps:**
1. Find the transcript `<session-id>.jsonl` in the project directory of the folder the session ran
   from: `~/.claude/projects/<project-slug>/`, where the slug is the folder's absolute path with
   `/` and spaces replaced by `-`.
2. Read line by line: one line is one JSON event.
3. Take records whose `type` is `user` or `assistant`.
4. Text comes from `message.content`: it is either a string or a list of blocks; from a list, take
   blocks with `type == "text"`.
5. Drop `tool_result` blocks. Most `type: "user"` records are tool results, not user messages.
6. Drop texts beginning with `<system-reminder>`, `<command-name>`, `<local-command-stdout>` —
   these are system inserts.
7. Write the markdown and state in it that tool-call results are not included. No sample script
   ships — write the extractor by steps 2–6.
8. Before sending the file outside, remember: transcripts may contain sensitive data the user
   pasted (e.g., financial or personal data).

**How to check it worked:** the finished extract contains neither tool-result markers nor the
beginnings of the system inserts dropped in steps 5–6 (here `tool_result`, `<system-reminder>`,
`<command-name>`, `<local-command-stdout>`) — a search of the file for each of them is empty; the
number of user messages in the extract is smaller than the number of user-type records in the
source transcript — the difference is made up of tool results and system inserts.
