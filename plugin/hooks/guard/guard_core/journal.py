"""Append-only writing of the guard's journals.
"""
from __future__ import annotations

import fcntl
import os
from pathlib import Path


def torn_tail(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                return False
            fh.seek(-1, os.SEEK_END)
            return fh.read(1) != b"\n"
    except FileNotFoundError:
        return False


def append_line(path: Path, line: str, *, fsync: bool = False) -> bool:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = line.encode("utf-8")
    with os.fdopen(os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600),
                   "a+b") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        size = os.fstat(fh.fileno()).st_size
        torn = size > 0 and os.pread(fh.fileno(), 1, size - 1) != b"\n"
        fh.write((b"\n" if torn else b"") + data)
        fh.flush()
        if fsync:
            os.fsync(fh.fileno())
    return torn
