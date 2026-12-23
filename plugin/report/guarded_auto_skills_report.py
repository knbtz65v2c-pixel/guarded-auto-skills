#!/usr/bin/env python3
"""Guarded Auto Skills detection report: read-only, no model, no network. A summary of what the guard blocked.

    python3 -I guarded_auto_skills_report.py --data <plugin data dir>            write reports/detection-report-<UTC>.json
    python3 -I guarded_auto_skills_report.py --data <plugin data dir> --stdout   print the report, write nothing

The plugin skill /guarded-auto-skills:detection-report runs this with --data "${CLAUDE_PLUGIN_DATA}".

What it reads: only the plugin's own data directory - guard_hooks.jsonl (blocked commands and reminders),
launcher_failures.jsonl and guard_diagnostics.jsonl (guard health), and whether hook_python exists. It does
not read the project, session transcripts, memory, settings or the network.

What it writes: one new file under <data>/reports/ (created exclusively, never overwritten), or nothing with
--stdout. Nothing outside the data directory.

Row contract: every row carries provenance without raw text, detector and version, source identity (sha256 of the
read file, hashed keys), uncertainty (unknown / NOT_CALIBRATED: no accepted calibration), review status and
promotion "none". A source that cannot be read is "unknown" with a kind and a reason, its rows are null and the
queue total is null; never 0. Only closed-vocabulary values, hashes, counts and ISO dates are copied from logs;
anything else becomes null and its path is listed in rejected_fields. Python 3.11 or newer.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent
HOOK_FILE = PLUGIN / "hooks" / "guard" / "guard_hook.py"
SCHEMA_VERSION = 2


# ---------- row contract ----------

UNKNOWN_KINDS = ("NOT_PROVIDED", "UNAVAILABLE", "READ_FAILURE", "MISSING_HISTORY")
ISO = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)?)?")


class Unknown(Exception):
    """A source gave no rows, for a reason of UNKNOWN_KINDS."""

    def __init__(self, kind: str, error_class: str | None = None, reason: str | None = None):
        assert kind in UNKNOWN_KINDS, kind
        super().__init__(kind)
        self.kind = kind
        self.error_class = error_class
        self.reason = reason


def is_enum(allowed) -> Callable[[Any], bool]:
    return lambda v: isinstance(v, str) and v in allowed


class Clean:
    """Copies a value only if its check passes; otherwise null, and the field path goes to rejected."""

    def __init__(self) -> None:
        self.rejected: list[str] = []

    def one(self, value: Any, check: Callable[[Any], bool], path: str, *, optional: bool = True) -> Any:
        if value is None and optional:
            return None
        if check(value):
            return value
        self.rejected.append(path)
        return None


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_text(text: str) -> str:
    return _sha_bytes(text.encode("utf-8"))


def _read_bytes(path: Path | None) -> bytes:
    if path is None:
        raise Unknown("NOT_PROVIDED")
    if not path.is_file():
        raise Unknown("UNAVAILABLE")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise Unknown("READ_FAILURE", type(exc).__name__) from None


def _artifact(kind: str, sha: str, **extra: Any) -> dict[str, Any]:
    return {"artifact_kind": kind, "sha256": sha, "generated_at": None, **extra}


def _row(queue: str, key: dict[str, Any], *, detector: dict[str, Any], artifact: dict[str, Any],
         origin: str, uncertainty: dict[str, Any], review_status: Any, facts: dict[str, Any],
         clean: Clean) -> dict[str, Any]:
    row_id = "DR-" + _sha_text(json.dumps([queue, detector["name"], artifact["sha256"], key],
                                          sort_keys=True, ensure_ascii=False))[:20]
    return {"row_id": row_id, "queue": queue, "detector": detector,
            "source_identity": {**artifact, "item_key": key},
            "provenance": {"origin": origin, "raw_text_included": False},
            "uncertainty": uncertainty, "review_status": review_status, "facts": facts,
            "rejected_fields": sorted(set(clean.rejected)), "promotion": "none"}


def _not_calibrated(**extra: Any) -> dict[str, Any]:
    return {"status": "unknown", "unknown_kind": "NOT_CALIBRATED", **extra}


def _source(name: str, queue: str | None, fn, *args) -> tuple[list, dict]:
    """Run one source. A queue source must return (rows: list, details: dict), a context source a dict; anything
    else is READ_FAILURE ContractViolation, never 'available, 0 rows'."""
    status: dict[str, Any] = {"source": name, "queue": queue, "input": None}
    try:
        result = fn(*args)
    except Unknown as exc:
        status.update(status="unknown", unknown_kind=exc.kind, error_class=exc.error_class, rows=None)
        if exc.reason:
            status["reason"] = exc.reason
        return [], status
    except Exception as exc:  # noqa: BLE001 - a failing source never brings the report down
        status.update(status="unknown", unknown_kind="READ_FAILURE", error_class=f"Unexpected:{type(exc).__name__}",
                      rows=None)
        return [], status
    if queue:
        if not (isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], list)
                and isinstance(result[1], dict)):
            status.update(status="unknown", unknown_kind="READ_FAILURE", error_class="ContractViolation", rows=None)
            return [], status
        rows, details = result
    else:
        if not isinstance(result, dict):
            status.update(status="unknown", unknown_kind="READ_FAILURE", error_class="ContractViolation", rows=None)
            return [], status
        rows, details = [], result
    status.update(status="available", rows=len(rows) if queue else None, details=details)
    return rows, status


# ---------- closed vocabularies (source: the hook and launcher of this plugin) ----------
def _guard_rules() -> tuple[str, ...]:
    """BLOCK_RULES of the guard, read from its source without running it; empty if it cannot be read."""
    try:
        tree = ast.parse(HOOK_FILE.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return ()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "BLOCK_RULES" for t in node.targets):
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                return ()
            if isinstance(value, tuple) and all(isinstance(v, str) for v in value):
                return value
    return ()


GUARD_RULES = _guard_rules()
REMINDER_CLASSES = ("automation", "change", "closure", "delivery", "history", "math", "retry", "sources")
LAUNCHER_FAILURE_KINDS = ("chosen_failed", "chosen_failed_to_run", "explicit_failed", "no_working_python",
                          "pin_failed", "plugin_files_missing")
# every diagnostic kind the hook, the observations adapter and the launcher can write (a test keeps
# this list in sync)
DIAGNOSTIC_KINDS = ("control_catalog_error", "hook_telemetry_error", "hook_unhandled_error",
                    "install_key_invalid", "install_key_read_error", "install_key_write_error",
                    "launcher_log_is_link",
                    "observation_adapter_error", "refusal_ledger_incomplete_line", "refusal_ledger_invalid_line",
                    "refusal_ledger_invalid_row", "refusal_ledger_read_error", "refusal_ledger_write_error")
DATE = re.compile(r"\d{4}-\d\d-\d\d")

REASON_NOTES = {
    "NO_DATA_DIR": "No plugin data directory was given (--data), so the plugin's logs could not be read.",
    "OUTSIDE_DATA_DIR": "The file is a link that resolves outside the plugin data directory; it is not read.",
    "FILE_ABSENT": "The log file does not exist: either nothing was recorded or the guard never ran; "
                   "the two cannot be told apart from this file alone.",
}


def _iso_date(value: Any) -> str | None:
    return value[:10] if isinstance(value, str) and ISO.fullmatch(value) and DATE.fullmatch(value[:10]) else None


_DATA_REAL: Path | None = None  # realpath of the data directory of the current build


def _inside_data(path: Path) -> bool:
    real = Path(os.path.realpath(path))
    return _DATA_REAL is not None and (real == _DATA_REAL or _DATA_REAL in real.parents)


def _read_jsonl(path: Path | None) -> tuple[list[dict], int, str]:
    """(valid object lines, rejected lines, sha256 of the file)."""
    if path is not None and not path.is_file():
        raise Unknown("UNAVAILABLE", reason="FILE_ABSENT")
    if path is not None and not _inside_data(path):
        raise Unknown("READ_FAILURE", reason="OUTSIDE_DATA_DIR")
    data = _read_bytes(path)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unknown("READ_FAILURE", "UnicodeDecodeError") from None
    rows, rejected = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            rejected += 1
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            rejected += 1
    if not rows and rejected:
        raise Unknown("READ_FAILURE", "NoValidLine")
    if not rows:
        raise Unknown("MISSING_HISTORY")
    return rows, rejected, _sha_bytes(data)


def _hook_detector() -> dict[str, Any]:
    try:
        module_sha = _sha_bytes(HOOK_FILE.read_bytes())
    except OSError:
        module_sha = None
    return {"name": "guarded-auto-skills.guard_hook", "module_sha256_now": module_sha, "artifact_schema_version": None,
            "producing_code_version": "UNKNOWN_NOT_RECORDED_IN_ARTIFACT"}


# ---------- errors queue: commands the guard blocked ----------

def errors_from_guard_log(path: Path | None) -> tuple[list, dict]:
    """One row per guard rule that blocked (or, in shadow mode, warned about) at least one Bash command."""
    entries, rejected_lines, sha = _read_jsonl(path)
    src = Clean()
    by_rule: dict[str, dict[str, Any]] = {}
    reminders = unknown_rules = dropped = 0
    for i, entry in enumerate(entries):
        decision = entry.get("decision")
        if decision == "context":
            reminders += 1
            continue
        if decision not in ("deny", "shadow") or entry.get("event") != "PreToolUse":
            src.rejected.append("entries[].decision")
            dropped += 1
            continue
        rules = entry.get("rules")
        if not isinstance(rules, list):
            src.rejected.append("entries[].rules")
            dropped += 1
            continue
        for rule in rules:
            if not is_enum(GUARD_RULES)(rule):
                src.rejected.append("entries[].rules[]")
                unknown_rules += 1
                continue
            slot = by_rule.setdefault(rule, {"blocked": 0, "warned": 0, "sessions": set(), "dates": []})
            slot["blocked" if decision == "deny" else "warned"] += 1
            if isinstance(entry.get("session_id"), str):
                slot["sessions"].add(_sha_text(entry["session_id"]))  # counted, never copied
            date = _iso_date(entry.get("at"))
            if date:
                slot["dates"].append(date)
            elif entry.get("at") is not None:
                src.rejected.append("entries[].at")
    dates = [d for d in (_iso_date(e.get("at")) for e in entries) if d]
    artifact = _artifact("guarded-auto-skills.guard_hooks.jsonl", sha, entries=len(entries),
                           last_entry_date=max(dates) if dates else None)
    detector = _hook_detector()
    out = []
    for rule in sorted(by_rule):
        slot = by_rule[rule]
        c = Clean()
        out.append(_row(
            "errors", {"pattern": "destructive_command_refused", "rule": rule}, detector=detector, artifact=artifact,
            origin="guard_decision_log", uncertainty=_not_calibrated(), review_status="unreviewed",
            facts={"blocked": slot["blocked"], "warned_in_shadow_mode": slot["warned"],
                   "distinct_sessions": len(slot["sessions"]),
                   "first_seen": min(slot["dates"]) if slot["dates"] else None,
                   "last_seen": max(slot["dates"]) if slot["dates"] else None},
            clean=c))
    return out, {"entries_read": len(entries), "rejected_lines": rejected_lines, "reminder_entries": reminders,
                 "unknown_rule_entries": unknown_rules, "dropped_entries": dropped,
                 "rule_list_entries": len(GUARD_RULES),
                 "rejected_fields": sorted(set(src.rejected))}


# ---------- context: not detectors ----------

def reminders_context(path: Path | None) -> dict[str, Any]:
    entries, rejected_lines, sha = _read_jsonl(path)
    src = Clean()
    counts: Counter = Counter()
    for entry in entries:
        if entry.get("decision") != "context":
            continue
        rules = entry.get("rules")
        if not isinstance(rules, list):
            src.rejected.append("entries[].rules")
            continue
        for rule in rules:
            if is_enum(REMINDER_CLASSES)(rule):
                counts[rule] += 1
            else:
                src.rejected.append("entries[].rules[]")
    return {"artifact_kind": "guarded-auto-skills.guard_hooks.jsonl", "sha256": sha, "is_detector": False,
            "reminders_by_class": dict(sorted(counts.items())), "rejected_lines": rejected_lines,
            "rejected_fields": sorted(set(src.rejected))}


def launcher_health_context(path: Path | None, pin: Path | None) -> dict[str, Any]:
    entries, rejected_lines, sha = _read_jsonl(path)
    src = Clean()
    counts: Counter = Counter()
    dates = []
    for entry in entries:
        kind = src.one(entry.get("kind"), is_enum(LAUNCHER_FAILURE_KINDS), "entries[].kind", optional=False)
        if kind:
            counts[kind] += 1
        date = _iso_date(entry.get("at"))
        if date:
            dates.append(date)
    return {"artifact_kind": "guarded-auto-skills.launcher_failures.jsonl", "sha256": sha, "is_detector": False,
            "failures_by_kind": dict(sorted(counts.items())), "first_seen": min(dates) if dates else None,
            "last_seen": max(dates) if dates else None, "interpreter_pinned": bool(pin and pin.is_file()),
            "rejected_lines": rejected_lines, "rejected_fields": sorted(set(src.rejected))}


def diagnostics_context(path: Path | None) -> dict[str, Any]:
    entries, rejected_lines, sha = _read_jsonl(path)
    src = Clean()
    counts: Counter = Counter()
    other = 0
    for entry in entries:
        kind = entry.get("kind")
        if is_enum(DIAGNOSTIC_KINDS)(kind):
            counts[kind] += 1
        else:
            other += 1  # counted only: a kind outside the vocabulary may carry text and is never copied
    return {"artifact_kind": "guarded-auto-skills.guard_diagnostics.jsonl", "sha256": sha, "is_detector": False,
            "diagnostics_by_kind": dict(sorted(counts.items())), "other_kinds": other,
            "rejected_lines": rejected_lines, "rejected_fields": sorted(set(src.rejected))}


def no_data_dir():
    raise Unknown("NOT_PROVIDED", reason="NO_DATA_DIR")


# ---------- assembly ----------

def build(data: Path | None) -> dict[str, Any]:
    global _DATA_REAL
    _DATA_REAL = Path(os.path.realpath(data)) if data is not None else None

    def at(name: str) -> Path | None:
        return data / name if data is not None else None

    hooks_log = at("guard_hooks.jsonl")
    no_data = no_data_dir
    plan = [
        ("errors:guard_blocks", "errors", "plugin-data/guard_hooks.jsonl",
         errors_from_guard_log if data else no_data, *((hooks_log,) if data else ())),
        ("context:guard_reminders", None, "plugin-data/guard_hooks.jsonl",
         reminders_context if data else no_data, *((hooks_log,) if data else ())),
        ("context:guard_launcher_health", None, "plugin-data/launcher_failures.jsonl",
         launcher_health_context if data else no_data,
         *((at("launcher_failures.jsonl"), at("hook_python")) if data else ())),
        ("context:guard_diagnostics", None, "plugin-data/guard_diagnostics.jsonl",
         diagnostics_context if data else no_data, *((at("guard_diagnostics.jsonl"),) if data else ())),
    ]
    queues: dict[str, list] = {"errors": []}
    sources = []
    for name, queue, label, fn, *args in plan:
        rows, status = _source(name, queue, fn, *args)
        status["input"] = label  # a fixed label, never a path
        if status.get("reason") in REASON_NOTES:
            status["reason_note"] = REASON_NOTES[status["reason"]]
        if queue:
            queues[queue].extend(rows)
        sources.append(status)
    summary = {}
    for queue, rows in queues.items():
        unknown = [s["source"] for s in sources if s["queue"] == queue and s["status"] == "unknown"]
        read = [s.get("details") or {} for s in sources if s["queue"] == queue and s["status"] == "available"]
        unknown_rules = sum(d.get("unknown_rule_entries", 0) for d in read)
        dropped = sum(d.get("dropped_entries", 0) for d in read)
        rejected = sum(d.get("rejected_lines", 0) for d in read)
        complete = not unknown and not unknown_rules and not dropped and not rejected
        summary[queue] = {"rows_from_available_sources": len(rows), "complete": complete,
                          "unknown_sources": unknown, "unknown_rule_entries": unknown_rules,
                          "dropped_entries": dropped, "rejected_lines": rejected,
                          "total": len(rows) if complete else None}
    return {
        "schema_version": SCHEMA_VERSION,
        "report": "guarded_auto_skills_detection_report",
        "mode": "read_only_no_model",
        "module_sha256": _sha_bytes(Path(__file__).read_bytes()),
        "reads": "only the plugin data directory" if data else "nothing (no data directory given)",
        "summary": summary,
        "sources": sources,
        "queues": queues,
        "promotion_performed": False,
        "boundaries": [
            "Rows are candidates for review, not confirmed errors.",
            "An unknown source has rows null and makes its queue total null; that is not 'found 0'.",
            "No calibration is accepted for these detectors: every row's uncertainty is unknown / NOT_CALIBRATED.",
            "Only closed-vocabulary values, hashes, counts and dates are copied; prompt and command text is never "
            "read (the guard logs do not store it) and no path is written.",
        ],
    }


def _write_new(data: Path, text: str) -> Path:
    folder = data / "reports"
    # One check, before anything is created: realpath also resolves an existing or dangling link named reports/.
    if not _inside_data(folder):
        raise SystemExit("refused: reports/ resolves outside the data directory; nothing was written")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:  # e.g. reports is a regular file: a clean refusal, no traceback and no path
        raise SystemExit("refused: reports/ is not a directory; nothing was written") from None
    if not folder.is_dir():
        raise SystemExit("refused: reports/ is not a directory; nothing was written")
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    for n in range(100):
        name = f"detection-report-{stamp}" + (f"-{n}" if n else "") + ".json"
        try:
            fd = os.open(folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        return folder / name
    raise SystemExit("refused: could not create a new report file")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", help="the plugin data directory (CLAUDE_PLUGIN_DATA); an absolute path")
    parser.add_argument("--stdout", action="store_true", help="print the full report and write nothing")
    args = parser.parse_args(argv)
    # Only an absolute path to an existing directory is accepted. An empty value (Path("") is the current
    # directory!), a relative path or an unexpanded "${CLAUDE_PLUGIN_DATA}" would otherwise make the report read
    # and write in the user's project: every plugin source becomes unknown (NO_DATA_DIR) and nothing is created.
    raw = (args.data or "").strip()
    data = Path(raw) if raw and os.path.isabs(raw) and Path(raw).is_dir() else None
    report = build(data)
    text = json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if args.stdout or data is None:
        sys.stdout.write(text)
        return 0
    written = _write_new(data, text)
    unknown = [{key: s.get(key) for key in ("source", "queue", "unknown_kind", "reason", "reason_note")}
               for s in report["sources"] if s["status"] == "unknown"]
    print(json.dumps({"summary": report["summary"], "unknown_sources": unknown, "written": "reports/" + written.name},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
