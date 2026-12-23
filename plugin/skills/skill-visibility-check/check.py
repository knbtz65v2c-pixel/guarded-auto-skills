#!/usr/bin/env python3
"""Claude Code skill visibility and triggering, read from the events of a short `claude -p` session,
not from the model's answer.

  python3 check.py visible <folder> <pattern>        which skills a session started in <folder> sees
  python3 check.py trigger <folder> <skill> <task>   whether a session given <task> opened <skill>

visible reads the `skills` list from the session's init event.
trigger looks for a Skill tool call with the skill's name.
The probe session gets only the Skill and Read tools; the instrument checks in the init event that the
available tools are exactly {Skill, Read} and refuses otherwise (any other tool, including MCP tools,
or a missing Skill tool).

Each probe is one `claude -p` session: a model call over the network (usage cost) and a session
transcript written by Claude Code into its projects directory.

One rule for skill names in every path (visible, trigger, batch.py): the name is taken exactly as the
session reports it, prefix included, and is never stripped (`skill_name`, `same_skill`). A skill installed
by a plugin may be reported as `<plugin>:<skill>`; a plugin skill and a same-named local skill stay
distinguishable. To check a plugin skill, give its full name (in visible — put the prefix into the pattern).

Exit code: 0 — the instrument worked; 3 — the instrument is broken (no init event — e.g., claude exited
with an error before starting the session —, the tool set is not exactly {Skill, Read}, the session
timed out).
"""
import json
import re
import subprocess
import sys

ALLOWED_TOOLS = "Skill,Read"
ALLOWED_SET = frozenset(ALLOWED_TOOLS.split(","))
SESSION_TIMEOUT_S = 900


def session(folder, prompt, turns):
    cmd = ["claude", "-p", prompt, "--max-turns", str(turns), "--output-format", "stream-json",
           "--verbose", "--tools", ALLOWED_TOOLS]
    try:
        proc = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, timeout=SESSION_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        fail(f"timeout: claude did not finish within {SESSION_TIMEOUT_S} s")
    events = []
    for line in proc.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if init is None:
        fail(f"no init event; claude exit code={proc.returncode}; stderr: {proc.stderr.strip()[-300:]}")
    tools = set(init.get("tools", []))
    if tools != ALLOWED_SET:
        fail(f"tool restriction did not apply, expected exactly {sorted(ALLOWED_SET)}, "
             f"extra: {sorted(tools - ALLOWED_SET)}, missing: {sorted(ALLOWED_SET - tools)}")
    return init, events


def skill_name(value):
    """A skill's name exactly as the session reports it — prefix included, never stripped."""
    return str(value or "")


def same_skill(reported, wanted):
    """The single comparison of a reported skill with the one being checked: full names must be equal."""
    return skill_name(reported) == wanted


def fail(message):
    print(f"INSTRUMENT BROKEN: {message}")
    sys.exit(3)


def visible(folder, pattern):
    init, _ = session(folder, "Answer with one word: ok", 1)
    skills = init.get("skills", [])
    hits = [skill_name(s) for s in skills if re.search(pattern, skill_name(s))]
    print(f"folder={folder}")
    print(f"skills_total={len(skills)} matched={len(hits)} {hits}")


def trigger(folder, skill, task):
    _, events = session(folder, task, 2)
    calls = []
    for e in events:
        if e.get("type") != "assistant":
            continue
        for block in e.get("message", {}).get("content", []):
            if block.get("type") == "tool_use":
                calls.append((block.get("name"), block.get("input", {})))
    opened = any(name == "Skill" and same_skill(inp.get("skill"), skill) for name, inp in calls)
    print(f"folder={folder}")
    print(f"task={task!r}")
    print(f"tool_calls={[(n, skill_name(i.get('skill'))) for n, i in calls]}")
    print("OPENED" if opened else "NOT OPENED")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "visible":
        visible(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == "trigger":
        trigger(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        print(__doc__)
        sys.exit(2)
