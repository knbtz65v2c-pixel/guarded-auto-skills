"""Validation of the guard's control catalog and observation records.
"""
from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Iterable


class ContractError(ValueError):
    pass


ERROR_STATUSES = {
    "candidate", "observed_open", "observed_resolved", "known_gap",
    "prevented_pre_release", "rejected", "superseded",
}
CONTROL_STATUSES = {"draft", "shadow", "advisory", "active_block", "paused", "revoked", "rejected"}
PRIVACY_CLASSES = {"public", "internal", "private", "secret"}


def _require_exact(record: dict[str, Any], required: Iterable[str], allowed: Iterable[str]) -> None:
    required_set, allowed_set = set(required), set(allowed)
    missing = sorted(required_set - record.keys())
    unknown = sorted(record.keys() - allowed_set)
    if missing:
        raise ContractError(f"missing fields: {', '.join(missing)}")
    if unknown:
        raise ContractError(f"unknown fields: {', '.join(unknown)}")


def _text(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")


def _timestamp(value: Any, name: str) -> None:
    _text(value, name)
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractError(f"{name} must be an ISO-8601 timestamp") from exc


def _optional_timestamp(value: Any, name: str) -> None:
    if value is not None:
        _timestamp(value, name)


def _string_list(value: Any, name: str, *, nonempty: bool = False, pattern: str | None = None) -> None:
    if not isinstance(value, list) or (nonempty and not value):
        raise ContractError(f"{name} must be a{' non-empty' if nonempty else ''} list")
    for item in value:
        _text(item, name)
        if pattern and not re.fullmatch(pattern, item):
            raise ContractError(f"invalid {name} value: {item}")
    if len(value) != len(set(value)):
        raise ContractError(f"{name} must not contain duplicates")


def validate_control_record(record: Any) -> None:
    if not isinstance(record, dict):
        raise ContractError("ControlRecord must be an object")
    fields = {"control_id", "error_ids", "mode", "matcher", "scope", "preconditions", "action", "fallback", "timeout_ms", "fail_mode", "negative_cases", "positive_cases", "status", "version", "rollback"}
    _require_exact(record, fields, fields)
    if not re.fullmatch(r"CTL-[0-9]{3,}", record["control_id"]):
        raise ContractError("invalid control_id")
    _string_list(record["error_ids"], "error_ids", nonempty=True, pattern=r"[a-z][a-z0-9-]*")
    _string_list(record["scope"], "scope", nonempty=True)
    _string_list(record["preconditions"], "preconditions")
    _string_list(record["negative_cases"], "negative_cases", nonempty=True)
    _string_list(record["positive_cases"], "positive_cases", nonempty=True)
    if record["mode"] not in {"review", "context", "ask", "check", "block"}:
        raise ContractError("invalid control mode")
    if record["status"] not in CONTROL_STATUSES:
        raise ContractError("invalid control status")
    matcher = record["matcher"]
    if not isinstance(matcher, dict):
        raise ContractError("matcher must be an object")
    _require_exact(matcher, {"kind", "deterministic", "config"}, {"kind", "deterministic", "config"})
    _text(matcher["kind"], "matcher.kind")
    if not isinstance(matcher["deterministic"], bool) or not isinstance(matcher["config"], dict):
        raise ContractError("invalid matcher")
    for name in ("action", "fallback", "rollback"):
        _text(record[name], name)
    if not isinstance(record["timeout_ms"], int) or isinstance(record["timeout_ms"], bool) or not 1 <= record["timeout_ms"] <= 5000:
        raise ContractError("timeout_ms must be an integer from 1 to 5000")
    if record["fail_mode"] not in {"open", "closed"}:
        raise ContractError("invalid fail_mode")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", record["version"]):
        raise ContractError("invalid version")


def validate_trigger_observation(record: Any) -> None:
    if not isinstance(record, dict):
        raise ContractError("TriggerObservation must be an object")
    fields = {"observation_id", "session_id", "turn_id", "tool_id", "control_id", "control_version", "observed_at", "decision", "input_hmac", "input_chars", "latency_ms", "outcome", "override", "verdict"}
    _require_exact(record, fields, fields)
    if not re.fullmatch(r"OBS-[A-Za-z0-9._-]+", record["observation_id"]):
        raise ContractError("invalid observation_id")
    for name in ("session_id", "turn_id", "tool_id"):
        if record[name] is not None and not isinstance(record[name], str):
            raise ContractError(f"{name} must be string or null")
    if not re.fullmatch(r"CTL-[0-9]{3,}", record["control_id"]):
        raise ContractError("invalid control_id")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", record["control_version"]):
        raise ContractError("invalid control_version")
    _timestamp(record["observed_at"], "observed_at")
    if record["decision"] not in {"no_match", "context", "ask", "check", "allow", "block", "error"}:
        raise ContractError("invalid decision")
    if not re.fullmatch(r"[a-f0-9]{64}", record["input_hmac"]):
        raise ContractError("invalid input_hmac")
    if not isinstance(record["input_chars"], int) or isinstance(record["input_chars"], bool) or record["input_chars"] < 0:
        raise ContractError("invalid input_chars")
    if not isinstance(record["latency_ms"], (int, float)) or isinstance(record["latency_ms"], bool) or record["latency_ms"] < 0:
        raise ContractError("invalid latency_ms")
    if record["outcome"] not in {"not_run", "allowed", "blocked", "failed", "unknown"}:
        raise ContractError("invalid outcome")
    if not isinstance(record["override"], bool):
        raise ContractError("override must be boolean")
    if record["verdict"] not in {"TP", "FP", "FN", "TN", "unknown"}:
        raise ContractError("invalid verdict")

