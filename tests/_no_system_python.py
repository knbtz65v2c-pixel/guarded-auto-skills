"""Keeps the macOS system Python (3.9, /usr/bin/python3 and the copies under Xcode and the command line tools) from
ever running during the tests.

Imported first by every test module. On import it
- creates stub executables python3, python3.9 and python3.10 in one folder; a stub only appends one line to the
  folder's calls.log and exits 1 (so it never passes the launcher's liveness check);
- puts that folder into PATH right before the first folder whose python3 is a system Python, in this process and in
  the env of every child started through subprocess (the launcher's lookup of python3 then finds the stub);
- refuses to start a child whose program, or whose GUARDED_AUTO_SKILLS_PYTHON, is a system Python (AssertionError).
check() raises AssertionError when a stub was called outside allowed(). NO_SYSTEM_PYTHON_DIR names an existing
folder to share one log across processes.
"""
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SYSTEM = {os.path.realpath(p) for p in ("/usr/bin/python3", "/Applications/Xcode.app/Contents/Developer/usr/bin/python3",
                                        "/Library/Developer/CommandLineTools/usr/bin/python3") if os.path.exists(p)}
STUBS = ("python3", "python3.9", "python3.10")
DIR = Path(os.environ.get("NO_SYSTEM_PYTHON_DIR") or tempfile.mkdtemp(prefix="no-system-python-")).resolve()
LOG = DIR / "calls.log"
_allowed = []


def _make_stubs():
    DIR.mkdir(parents=True, exist_ok=True)
    for name in STUBS:
        stub = DIR / name
        if not stub.exists():
            stub.write_text(f'#!/bin/sh\nprintf "%s %s %s\\n" "${{NO_SYSTEM_PYTHON_ALLOW:-unallowed}}" '
                            f'"${{NO_SYSTEM_PYTHON_TEST:--}}" "${{0##*/}}" >> "{LOG}"\nexit 1\n')
            stub.chmod(0o755)
    LOG.touch()


def _system_file(found):
    real = os.path.realpath(found)
    return real in SYSTEM or any(f"/Versions/{v}/" in real for v in ("3.9", "3.10"))


def is_system(program, path=None):
    if not program:
        return False
    found = program if "/" in str(program) else shutil.which(str(program), path=path)
    return bool(found) and os.path.exists(found) and _system_file(found)


def guard_path(value):
    parts = [p for p in str(value).split(os.pathsep) if p and Path(p).resolve() != DIR]
    for i, part in enumerate(parts):
        if any(os.path.exists(os.path.join(part, n)) and _system_file(os.path.join(part, n)) for n in STUBS):
            return os.pathsep.join(parts[:i] + [str(DIR)] + parts[i:])
    return os.pathsep.join(parts)


def _test_id():
    frame = sys._getframe(2)
    while frame is not None:
        obj = frame.f_locals.get("self")
        if isinstance(obj, unittest.TestCase):
            return obj.id()
        frame = frame.f_back
    return "-"


_original_init = subprocess.Popen.__init__


def _init(self, args, *rest, **kw):
    env = dict(os.environ if kw.get("env") is None else kw["env"])
    if "PATH" in env:
        env["PATH"] = guard_path(env["PATH"])
    env["NO_SYSTEM_PYTHON_TEST"] = _test_id().replace(" ", "_")
    env.setdefault("NO_SYSTEM_PYTHON_DIR", str(DIR))
    if _allowed:
        env["NO_SYSTEM_PYTHON_ALLOW"] = "allowed"
    else:
        env.pop("NO_SYSTEM_PYTHON_ALLOW", None)
    kw["env"] = env
    program = kw.get("executable") or (args if isinstance(args, (str, bytes, os.PathLike)) else args[0])
    if not kw.get("shell") and is_system(os.fsdecode(program), env.get("PATH")):
        with open(LOG, "a") as fh:
            fh.write(f"{'allowed' if _allowed else 'unallowed'} {env['NO_SYSTEM_PYTHON_TEST']} direct:{os.fsdecode(program)}\n")
        raise AssertionError(f"a system Python would run: {os.fsdecode(program)}")
    if is_system(env.get("GUARDED_AUTO_SKILLS_PYTHON"), env.get("PATH")):
        with open(LOG, "a") as fh:
            fh.write(f"{'allowed' if _allowed else 'unallowed'} {env['NO_SYSTEM_PYTHON_TEST']} explicit:{env['GUARDED_AUTO_SKILLS_PYTHON']}\n")
        raise AssertionError(f"GUARDED_AUTO_SKILLS_PYTHON names a system Python: {env['GUARDED_AUTO_SKILLS_PYTHON']}")
    _original_init(self, args, *rest, **kw)


@contextlib.contextmanager
def allowed():
    """A stub call inside this block is the test's own scenario (a python3 lookup that must find nothing working)."""
    _allowed.append(True)
    try:
        yield
    finally:
        _allowed.pop()


def calls(log=None):
    log = Path(log or LOG)
    return [line.split() for line in log.read_text().splitlines() if line.strip()] if log.exists() else []


def check(log=None):
    bad = [c for c in calls(log) if c[0] != "allowed"]
    if bad:
        raise AssertionError(f"a system Python stub was called without the test's leave: {bad[:20]}")


_make_stubs()
os.environ["PATH"] = guard_path(os.environ.get("PATH", "/usr/bin:/bin"))
os.environ["NO_SYSTEM_PYTHON_DIR"] = str(DIR)
subprocess.Popen.__init__ = _init
