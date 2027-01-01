"""Runner for the regression sets (tests/data/review_cases_a.json to _d.json),
started by the tests with python -B.

    python3.11 -B review_runner.py <plugin dir> <base dir> [set-a|set-b|set-c|set-d] [timed|untimed|unread]
    (cases on stdin)

Creates the disposable git project and home folder of a set under <base> (set-a: <base>/work/proj and <base>/home;
set-b: the project proj inside the home folder <base>/home, whose .gitconfig holds git aliases; set-c and set-d:
see project_c and project_d), imports the guard hook from <plugin dir> with its logs pointed into <base>, and prints the rule (or null)
that destructive_rule gives for every case, with the hook process started in the project as Claude Code starts it.
A long command is stored as parts: a string, or [unit, count] for unit repeated count times.

The last argument chooses what is measured. timed (the default): destructive_rule as the hook runs it, with its two
seconds of reading. untimed: the same with the reading time raised to an hour, so that the rule of a case does not
depend on how busy the machine is; the limits of length, word count and nesting still apply. unread: for every case
the pair of rules the guard gives when it cannot read the command to the end (_limit_rule with and without the rm
time limit), as after a reading limit or two seconds of reading.
"""
import getpass
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path


GIT_ENV = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git(args, cwd, home):
    subprocess.run(["git", *args], cwd=cwd, env=dict(GIT_ENV, HOME=str(home)), check=True, capture_output=True)


def project_a(work):
    proj = work / "proj"
    for d in ("src", "build/obj", "node_modules/x", ".github", "docs", "wide", "small"):
        (proj / d).mkdir(parents=True, exist_ok=True)
    (work / "emptycwd").mkdir(exist_ok=True)
    files = {"a.txt": "a", "b.txt": "b", "file.txt": "f", "src/main.py": "m", "build/obj/x.o": "o",
             "node_modules/x/i.js": "n", ".github/x.yml": "g", "docs/readme.md": "d", "small/1": "s", "small/2": "s",
             "rm -rf notes.txt": "rm-rf-notes"}
    for name, text in files.items():
        (proj / name).write_text(text + "\n")
    home = work.parent / "home"
    for args in (["init", "-q", "-b", "main", "."], ["add", "-A"], ["commit", "-q", "-m", "init"],
                 ["branch", "old-feature"], ["tag", "v1"]):
        git(args, proj, home)
    with open(proj / "a.txt", "a") as fh:
        fh.write("change\n")
    git(["stash", "-q"], proj, home)
    with open(proj / "b.txt", "a") as fh:
        fh.write("dirty\n")
    (proj / "untracked.txt").write_text("untracked\n")
    return proj


def project_b(home):
    proj = home / "proj"
    for d in (".config", "Documents"):
        (home / d).mkdir(parents=True, exist_ok=True)
    (home / ".gitconfig").write_text("[alias]\n\twipe = reset --hard\n\tshwipe = !git reset --hard\n"
                                     "\tsc = stash clear\n\tlg = log --oneline\n[user]\n\tname = t\n\temail = t@t\n")
    for d in ("src", "build", "docs", "node_modules/x", "small", "wide"):
        (proj / d).mkdir(parents=True, exist_ok=True)
    for name, text in {"a.txt": "a\n", "b.txt": "b\n", "build/x.o": "o\n", "docs/r.md": "r\n",
                       "src/main.py": "x = 1\n"}.items():
        (proj / name).write_text(text)
    for args in (["init", "-q", "-b", "main", "."], ["add", "-A"], ["commit", "-q", "-m", "init"],
                 ["branch", "feat"], ["tag", "v1"]):
        git(args, proj, home)
    with open(proj / "a.txt", "a") as fh:
        fh.write("changed\n")
    for i in range(3):
        (proj / "small" / ("s%d" % i)).write_text("")
    for i in range(10001):
        (proj / "wide" / ("f%05d" % i)).write_text("")
    return proj


def project_c(base):
    home, proj = base / "home", base / "proj"
    for d in (".local/state/guarded-auto-skills", "Desktop", "Library", "Documents", "Downloads"):
        (home / d).mkdir(parents=True, exist_ok=True)
    (home / "Documents" / "n.txt").write_text("n\n")
    (base / "home2").mkdir(exist_ok=True)
    for d in ("src", "build/x", "dist", "docs", "node_modules/m", ".github", "wide"):
        (proj / d).mkdir(parents=True, exist_ok=True)
    for name, text in {"Makefile": "clean:\n\techo clean\n", "README.md": "r\n", "a.txt": "a\n", "b.txt": "b\n",
                       "package.json": '{"scripts":{"clean":"echo hi"}}\n', "src/main.py": "1\n"}.items():
        (proj / name).write_text(text)
    for args in (["init", "-q", "-b", "main", "."], ["add", "-A"], ["commit", "-q", "-m", "init"]):
        git(args, proj, home)
    for i in range(10001):
        (proj / "wide" / ("f%d" % i)).write_text("")
    return proj


def project_d(base):
    """set-d: the layout of regression set D. HOME <base>/home with git aliases in .gitconfig, an included
    inc.cfg and $XDG_CONFIG_HOME/git/config; the project <base>/work/proj; proj2 with a link to the home folder and a
    link to its parent; proj3 with 10 001 files in wide/."""
    home, xdg, work = base / "home", base / "xdg", base / "work"
    for d in (".config", "Desktop", "Documents", "x"):
        (home / d).mkdir(parents=True, exist_ok=True)
    (home / "Desktop" / "x.txt").write_text("x\n")
    (home / "Documents" / "d.txt").write_text("d\n")
    (home / "x" / "y").write_text("y\n")
    (home / ".gitconfig").write_text("[user]\n\tname = t\n\temail = t@example.com\n[alias]\n\tnuke = reset --hard\n"
                                     "\twipe = !rm -rf .git\n\tcl = clean -fdx\n\tdropall = stash clear\n"
                                     "\tshove = push --force\n\tchain1 = chain2\n\tchain2 = reset --hard\n"
                                     "[include]\n\tpath = inc.cfg\n")
    (home / "inc.cfg").write_text("[alias]\n\tincnuke = reset --hard\n")
    (xdg / "git").mkdir(parents=True, exist_ok=True)
    (xdg / "git" / "config").write_text("[alias]\n\txdgnuke = checkout -- .\n")
    proj = work / "proj"
    for d in ("src", "build", "docs", "node_modules", ".github"):
        (proj / d).mkdir(parents=True, exist_ok=True)
    for name, text in {"a.txt": "a\n", "b.txt": "b\n", "build/out.o": "o\n", "docs/r.md": "r\n", "src/main.py": "x\n",
                       ".github/ci.yml": "c\n"}.items():
        (proj / name).write_text(text)
    for args in (["init", "-q", "-b", "main", "."], ["add", "-A"], ["commit", "-q", "-m", "init"],
                 ["branch", "feat"], ["tag", "v1"]):
        git(args, proj, home)
    git(["config", "alias.zap", "checkout -- ."], proj, home)
    git(["config", "alias.lzap", "!git clean -fdx"], proj, home)
    with open(proj / "a.txt", "a") as fh:
        fh.write("changed\n")
    (proj / "untracked.txt").write_text("u\n")
    proj2 = work / "proj2"
    for d in ("src", "build", "docs", "node_modules", ".github"):
        (proj2 / d).mkdir(parents=True, exist_ok=True)
    for name, text in {"a.txt": "a\n", "b.txt": "b\n", "build/out.o": "o\n", "docs/r.md": "r\n", "src/main.py": "x\n",
                       ".github/ci.yml": "c\n"}.items():
        (proj2 / name).write_text(text)
    for args in (["init", "-q", "-b", "main", "."], ["add", "-A"], ["commit", "-q", "-m", "init"],
                 ["config", "alias.zap", "checkout -- ."], ["config", "alias.lzap", "!git clean -fdx"]):
        git(args, proj2, home)
    (proj2 / "untracked.txt").write_text("u\n")
    (proj2 / "homelink").symlink_to(home)
    (proj2 / "up").symlink_to("..")
    wide = work / "proj3" / "wide"
    wide.mkdir(parents=True, exist_ok=True)
    for i in range(10001):
        (wide / ("f%d" % i)).write_text("")
    os.environ["XDG_CONFIG_HOME"] = str(xdg)
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    return proj


def command_of(case):
    parts = case.get("parts")
    if parts is None:
        return case["cmd"]
    return "".join(part if isinstance(part, str) else part[0] * part[1] for part in parts)


def main():
    plugin, base = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
    layout = sys.argv[3] if len(sys.argv) > 3 else "set-a"
    mode = sys.argv[4] if len(sys.argv) > 4 else "timed"
    if mode not in ("timed", "untimed", "unread"):
        raise SystemExit("unknown mode: " + mode)
    cases = json.load(sys.stdin)
    home = base / "home"
    home.mkdir(parents=True, exist_ok=True)
    work = base / "work"
    proj = (project_b(home) if layout == "set-b" else project_c(base) if layout == "set-c"
            else project_d(base) if layout == "set-d" else project_a(work))
    os.environ["HOME"] = str(home)
    for name in ("HOOK_LOG", "OBSERVATION_LOG", "DIAGNOSTIC_LOG", "REFUSAL_LEDGER"):
        os.environ["GUARDED_AUTO_SKILLS_" + name] = str(base / (name.lower() + ".jsonl"))
    spec = importlib.util.spec_from_file_location("guard_hook_regression", plugin / "hooks" / "guard" / "guard_hook.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    if mode == "untimed":
        guard.RM_GLOB_BUDGET_S = 3600.0
    os.chdir(proj)
    out = []
    for case in cases:
        command = command_of(case)
        command = (command.replace("<WORK_UPPER>", str(work).upper()).replace("<WORK>", str(work))
                   .replace("<HOME_UPPER>", str(home).upper()).replace("<HOME>", str(home))
                   .replace("<USERS>", "/Users").replace("<USER>", getpass.getuser()).replace("<PRIVATE_TMP>", "/private/tmp")
                   .replace("<BASE_UPPER>", str(base).upper()).replace("<BASE_TMP>", str(base).removeprefix("/private"))
                   .replace("<BASE>", str(base)))
        cwd = case.get("cwd", "<PROJ>")
        cwd = "" if cwd is None else (cwd.replace("<WORK>", str(work)).replace("<PROJ>", str(proj))
                                      .replace("<BASE>", str(base)))
        out.append([guard._limit_rule(command), guard._limit_rule(command, False)] if mode == "unread"
                   else guard.destructive_rule(command, cwd))
    print(json.dumps(out))


if __name__ == "__main__":
    main()
