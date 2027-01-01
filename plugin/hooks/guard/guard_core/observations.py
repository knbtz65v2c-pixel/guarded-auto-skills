"""Decision observations of the guard: one bounded record per matched rule, without prompt or command text.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterable

from .contracts import ContractError, validate_control_record, validate_trigger_observation


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _open_no_link(path: Path, flags: int, mode: str):
    fd = os.open(path, flags | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    return os.fdopen(fd, mode, **({} if "b" in mode else {"encoding": "utf-8"}))


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    from .journal import append_line
    append_line(path, json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def record_diagnostic(path: Path | None, *, source: str,
                      error: BaseException, observed_at: str | None = None) -> None:
    if path is None:
        return
    # The kind identifies the catalog; neither its path nor the exception
    # message belongs in the privacy-preserving diagnostics journal.
    _append_jsonl(path, {
        "at": observed_at or _now(),
        "kind": "control_catalog_error",
        "source": source,
        "error_type": type(error).__name__,
        "fail_mode": "open",
    })


def control_refs_for_rules(catalog: Path, rule_names: Iterable[str], *,
                           disabled: Iterable[str] = (), source: str = "runtime",
                           diagnostics: Path | None = None,
                           observed_at: str | None = None) -> list[tuple[str, str]]:
    wanted, disabled_ids = set(rule_names), set(disabled)
    try:
        payload = json.loads(catalog.read_text(encoding="utf-8"))
        controls = payload["controls"]
        if not isinstance(controls, list):
            raise TypeError("controls must be a list")
        refs = []
        for control in controls:
            validate_control_record(control)
            name = control["matcher"]["config"].get("legacy_rule_name")
            if name in wanted and control["control_id"] not in disabled_ids:
                refs.append((control["control_id"], control["version"]))
        return refs
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError,
            AttributeError, RecursionError, ContractError) as exc:
        try:
            record_diagnostic(diagnostics, source=source, error=exc,
                              observed_at=observed_at)
        except OSError:
            pass
        return []


def stable_source_event_id(event: dict[str, Any], input_sha256: str) -> str:
    for key in ("turn_id", "uuid", "event_id"):
        value = event.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    parts = [str(event.get("session_id") or "no-session"),
             str(event.get("hook_event_name") or "unknown"), input_sha256]
    return "fallback-" + hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def build_observations(*, event: dict[str, Any], control_refs: Iterable[tuple[str, str]],
                       raw_input: str, decision: str, outcome: str,
                       latency_ms: float, observed_at: str | None = None,
                       override: bool = False, verdict: str = "unknown",
                       input_key: bytes | None = None) -> list[dict[str, Any]]:
    digest = (hmac.new(input_key, raw_input.encode("utf-8", "replace"), hashlib.sha256).hexdigest() if input_key
              else os.urandom(32).hex())
    source_event_id = stable_source_event_id(event, digest)
    at = observed_at or _now()
    rows = []
    for control_id, version in dict.fromkeys(control_refs):
        identity = "\0".join((source_event_id, control_id, version, digest, decision))
        row = {
            "observation_id": "OBS-" + hashlib.sha256(identity.encode()).hexdigest()[:32],
            "session_id": str(event["session_id"]) if event.get("session_id") is not None else None,
            "turn_id": source_event_id,
            "tool_id": str(event["tool_name"]) if event.get("tool_name") is not None else None,
            "control_id": control_id,
            "control_version": version,
            "observed_at": at,
            "decision": decision,
            "input_hmac": digest,
            "input_chars": len(raw_input),
            "latency_ms": max(0.0, float(latency_ms)),
            "outcome": outcome,
            "override": bool(override),
            "verdict": verdict,
        }
        validate_trigger_observation(row)
        rows.append(row)
    return rows


def _append_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    with _open_no_link(path, os.O_RDWR | os.O_APPEND, "a+b") as output:
        output.seek(0, 2)
        if output.tell():
            output.seek(-1, 2)
            if output.read(1) != b"\n":
                output.write(b"\n")
        for row in rows:
            output.write((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))


def _append_by_scan(path: Path, pending: list[dict[str, Any]]) -> int:
    seen: set[str] = set()
    try:
        with path.open("rb") as existing:
            for line in existing:
                try:
                    value = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, ValueError, RecursionError):
                    continue
                ident = value.get("observation_id") if isinstance(value, dict) else None
                if isinstance(ident, str):
                    seen.add(ident)
    except FileNotFoundError:
        pass
    fresh = [row for row in pending if row["observation_id"] not in seen]
    if fresh:
        _append_rows(path, fresh)
    return len(fresh)


def append_observations(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    pending = list(rows)
    if not pending:
        return 0
    for row in pending:
        validate_trigger_observation(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with _open_no_link(lock_path, os.O_WRONLY | os.O_APPEND, "a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        index_path = path.with_name(path.name + ".index.sqlite3")
        connection: sqlite3.Connection | None = None
        try:
            if index_path.is_symlink():
                raise sqlite3.OperationalError("index path is a link")
            connection = sqlite3.connect(index_path)
            connection.execute("CREATE TABLE IF NOT EXISTS seen (observation_id TEXT PRIMARY KEY)")
            connection.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            current_size = path.stat().st_size if path.exists() else 0
            stored = connection.execute(
                "SELECT value FROM metadata WHERE key = 'log_bytes'"
            ).fetchone()
            if stored is None or int(stored[0]) != current_size:
                seen_ids: set[str] = set()
                try:
                    with path.open("rb") as existing:
                        for line in existing:
                            try:
                                value = json.loads(line.decode("utf-8"))
                            except (UnicodeDecodeError, ValueError, RecursionError):
                                continue
                            ident = value.get("observation_id") if isinstance(value, dict) else None
                            if isinstance(ident, str):
                                seen_ids.add(ident)
                except FileNotFoundError:
                    pass
                with connection:
                    connection.execute("DELETE FROM seen")
                    connection.executemany(
                        "INSERT OR IGNORE INTO seen(observation_id) VALUES (?)",
                        ((ident,) for ident in seen_ids),
                    )
                    connection.execute(
                        "INSERT OR REPLACE INTO metadata(key, value) VALUES ('log_bytes', ?)",
                        (str(current_size),),
                    )
            fresh = [
                row for row in pending
                if connection.execute(
                    "SELECT 1 FROM seen WHERE observation_id = ?", (row["observation_id"],)
                ).fetchone() is None
            ]
            if fresh:
                _append_rows(path, fresh)
                new_size = path.stat().st_size
                with connection:
                    connection.executemany(
                        "INSERT OR IGNORE INTO seen(observation_id) VALUES (?)",
                        ((row["observation_id"],) for row in fresh),
                    )
                    connection.execute(
                        "INSERT OR REPLACE INTO metadata(key, value) VALUES ('log_bytes', ?)",
                        (str(new_size),),
                    )
            return len(fresh)
        except (sqlite3.Error, ValueError):
            if connection is not None:
                connection.close()
                connection = None
            try:
                index_path.unlink(missing_ok=True)
            except OSError:
                pass
            return _append_by_scan(path, pending)
        finally:
            if connection is not None:
                connection.close()
