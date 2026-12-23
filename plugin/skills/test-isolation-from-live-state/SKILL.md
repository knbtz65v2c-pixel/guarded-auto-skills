---
name: test-isolation-from-live-state
description: Isolate a test or verification script from live logs and state files, and compare them before and after the run. Use when a test calls a function that writes files, logs, databases or external services, when it substitutes HOME, paths or the environment, or when synthetic records turn up in a live log.
---

# Isolating a test from live state

**When to use:** a test or verification script calls a live function that writes logs or state files;
the script substitutes `HOME`, paths, environment variables or functions; records left by a test have
appeared in a live file.
Typical requests: test entries showed up in the production log; running the suite modified the real state file; fixtures leaked into the live database; the tests overwrote my config in the home directory; mock HOME and restore it afterwards; point the journal path to a temp dir during tests; checksum the live files before and after the test run; clean up fake rows the tests wrote.

The rule: a test must not write to live state. Log paths must be overridable; the test sets a temporary
file before the module is imported and separately asserts that the live file did not change.

**When not to use:** a test of a pure function without side effects; a live script that is supposed to
write state. Nor illness, flu, sick leave or medical advice.

**Steps:**
1. Before calling a live function, find out which files it writes, deep along the whole call path (and
   what state outside files — databases, external services) — not "which ones did I substitute" but which
   ones exist on that path at all.
2. Make the destination of logs and state overridable in whatever way the callee accepts at all (a call
   parameter, an environment variable such as `APP_AUDIT_LOG`, a settings file). If the destination is
   hard-wired inside the callee and nothing overrides it, isolate not the destination but the call's
   environment: run in a separate disposable environment (its own copy of directories, variables and
   credentials, into which the callee will write). Put the substitution in place before the moment the
   destination is fixed: for a module that reads the path at import — before import; for a separate
   process — before launch.
3. Add every new state file to the shared registry (a shared registry of state paths; if there is none,
   create a list of state paths that the isolation test iterates over). The isolation test iterates over
   the registry itself, so a new file comes under the check the moment it is added.
4. A state file that lives inside another component's isolated directory takes only its name from the
   registry, and its directory from that component. A module with its own root directory (a constant such as
   `HERE`) passes it to the function that builds state paths as an explicit base parameter (e.g., a `base` argument): a
   call without the base silently leads to the live file.
5. From every registry entry take a comparable fingerprint before and after the run — whatever that state
   allows: for a file, a checksum (e.g., MD5); for state without a file, a sample from the store itself
   (the number and content of relevant records, or a digest of a query response). The comparison is a
   separate assertion inside the test, not just "my own objects are intact".
6. If the script substitutes the environment, save the original value (the string) before substituting,
   not the function that computes it:
   ```python
   real_home = os.environ["HOME"]
   ...
   os.environ["HOME"] = real_home
   ```
   A call in the restore block (`finally`, `tearDown`, `__exit__`) is a sign of a defect: it reads the
   very state being restored.
7. The "live file changed" check went red — first establish what exactly changed: compare the live file
   with an independent copy of its previous state (a snapshot taken before the run, a backup, a
   version-control record — if the file is tracked there; in git, `git status`), and separately — which
   address the measurement itself reads from. This distinguishes whether the live file or the measurement
   is broken (the read address was substituted). Confirm the hypothesis with a separate experiment.
8. Synthetic data has already been poured in — delete the synthetic lines (in a non-line file, delete the
   synthetic records with the file format's own means; restore from the pre-run copy only if a single run
   wrote the file after the copy), keeping a copy in a designated place (e.g., `backups/`), and say so out
   loud.
9. In a state counter that a decision is based on, do not swallow exceptions (`except Exception: pass`) —
   name them out loud.

**How to check it worked:** the fingerprints of all registry entries (for files, MD5) match before and
after the run; version control shows no changes to live files (in git, `git status`); after restoration
the environment equals the saved strings.
