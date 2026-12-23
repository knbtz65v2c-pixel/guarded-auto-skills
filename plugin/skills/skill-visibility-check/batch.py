#!/usr/bin/env python3
"""Batch measurement of skill triggering: which skills a session opened on each task.

  python3 batch.py <tasks.json> <launch folder> <result.jsonl> <number of parallel sessions>

Tasks file: {"positive": [{"name": "<skill>", "task": "<task>"}, …], "negative": ["<task>", …]}.
positive — tasks on which skill `name` must open; negative — unrelated tasks on which no skill
must open. Each result line is JSON with the field `opened`.

The summary separates three outcomes of a skill's task: own skill opened (own), only a neighbouring
skill opened (NEIGHBOUR), none opened (NONE). Sessions are the same as in `check.py trigger`:
only Skill and Read are available.
"""
import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_spec = importlib.util.spec_from_file_location("check", Path(__file__).resolve().parent / "check.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def run_one(folder, job):
    kind, name, task = job
    try:
        _, events = check.session(folder, task, 2)
    except SystemExit:
        return {"kind": kind, "name": name, "task": task, "error": "instrument broken"}
    opened = []
    for e in events:
        if e.get("type") != "assistant":
            continue
        for block in e.get("message", {}).get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == "Skill":
                opened.append(check.skill_name(block.get("input", {}).get("skill")))
    return {"kind": kind, "name": name, "task": task, "opened": opened}


def outcome(r):
    if "error" in r:
        return "INSTRUMENT"
    if r["kind"] == "neg":
        return "clean" if not r["opened"] else "FALSE"
    if any(check.same_skill(o, r["name"]) for o in r["opened"]):
        return "own"
    return "NEIGHBOUR" if r["opened"] else "NONE"


def main(tasks_path, folder, out_path, workers):
    tasks = json.load(open(tasks_path, encoding="utf-8"))
    jobs = [("pos", t["name"], t["task"]) for t in tasks.get("positive", [])]
    jobs += [("neg", None, t) for t in tasks.get("negative", [])]
    counts = {}
    with ThreadPoolExecutor(workers) as pool, open(out_path, "w", encoding="utf-8") as out:
        for r in pool.map(lambda j: run_one(folder, j), jobs):
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
            out.flush()
            o = outcome(r)
            counts[o] = counts.get(o, 0) + 1
            print(f"{o:10s} {r['kind']} {r['name'] or '-'} -> {r.get('opened', r.get('error'))}", flush=True)
    print("TOTAL", json.dumps(counts, ensure_ascii=False))
    return 3 if counts.get("INSTRUMENT") else 0


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])))
