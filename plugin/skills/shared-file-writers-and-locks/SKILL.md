---
name: shared-file-writers-and-locks
description: Diagnose a shared file written by several processes and a flock lock that stopped protecting it — find every writer by the file name, compare the lock's inode. Use when a race or corruption of an archive or journal is suspected, two instances of a long-running process are running, or a lock is being fixed or added.
---

# Who writes the shared file and whether the lock holds

**When to use:** a suspected race or corruption of a shared file (archive, journal, state file); two
instances of the same process despite `flock`; before fixing or adding a lock.
Typical requests: the journal has interleaved or truncated lines; two copies of the daemon are running at once; the lockfile doesn't stop a second instance; the CSV got corrupted after concurrent appends; who else writes to this archive; add file locking; the lock file was recreated after git reset; another process deleted the pid file; parallel writers clobber the state file.

**When not to use:** a file written by one process and read by the same process; a logical error in the data
itself.

**Steps:**
1. The first question is not "is the lock taken" but "who else writes this file". `grep` by the file name,
   not by a function name (if the path is assembled from parts, search by the parts of the path and by the
   place where the path is built). For each writer found, check whether they share one implementation.
2. Found a separate copy of the code that writes the file — reduce it to an adapter over the implementation in use instead of
   syncing it by hand. A lock protects against concurrency, not against different algorithms.
3. Keep the lock mechanism in a leaf module: if the lock cannot be taken without importing half the system,
   a second lock will appear, and two different locks over one file amount to no lock.
4. Two instances despite `flock` — check whether the lock file was recreated (`flock` is held on the inode
   of the open descriptor, not on the path):
   - the inode the process holds — from the list of its open descriptors
     (`lsof -p <pid> | grep <lock file>`);
   - the inode and birth time of the file on disk — by querying the file's metadata at the lock path
     (macOS/BSD: `stat -f "%i %SB" <lock file>`, Linux: `stat -c "%i %w" <lock file>`);
   - what recreated the file at this path by the time of its birth — in the log of the mechanism that
     manages files by path: version control history (in git, `git reflog --date=iso`, a
     `reset: moving to HEAD` line near the birth time), a deployment, rotation or directory cleanup log;
   - whether the lock path falls under such a mechanism (in git, `git ls-files | grep lock`; for rotation
     and cleanup — their path-pattern rules).
   The inode held by the process differs from the one on disk — protection is lost.
5. Close the cause:
   - lock and pid files live outside the mechanism that recreates files by path, and in its exclusion list
     (in git, `.gitignore`);
   - neither the module nor a test writes to the live lock path other than via `open(..., "a+")`;
   - always read the PID from the lock file and the pid file; treat a live foreign process with a free
     `flock` the same as with a held one;
   - compare the open lock's inode with the disk at startup and on every tick, warning in the log once per
     transition;
   - on exit, delete the pid file only if it holds your own PID.
6. A guard on a temporary working folder, with a mutation "remove the PID check" that reproduces two
   instances; on the mutation the guard must turn red.

**How to check it worked:** `grep` by the file name finds one writer implementation; the process's lock file
and pid file are not covered by the mechanism that recreates files by path (in git, `git ls-files` does not
list them, they are in `.gitignore`, `git check-ignore -v` names them; outside git, the rotation and
directory cleanup rules do not touch them); the inode from `lsof` matches `stat`; the guard test "the lock
survives recreation of the file" turns red on the mutation and green without it.
