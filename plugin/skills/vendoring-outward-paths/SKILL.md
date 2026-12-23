---
name: vendoring-outward-paths
description: Check outward paths after copying or moving modules — find the root by a marker, verify real access to the resource, keep one copy of the path rule. Use when vendoring, moving a directory, changing tree depth or module resolution order (sys.path and its analogues), or when a key, config or directory cannot be found after a move.
---

# Outward paths after a move or vendoring

**When to use:** modules were copied or moved to a different depth of the tree; the `sys.path` order changes
and a module may load from another copy; after a move a key, config, archive or directory cannot be found; a
check stage prints "not installed / skipping".
Typical requests: after moving the folder the config is not found; copied the module into another repo and the paths broke; parents[2] now points to the wrong directory; FileNotFoundError after restructuring the package; after relocation the tool says it is not installed and skips; the wrong copy of the module gets imported; locate the project root by a marker file; the data directory went missing after the move.

Rule: moving and vendoring break relative paths that point outward. A copy keeps the code, but a path
computed N levels up from `__file__` breaks at a new tree depth. Go through all copied files in one pass;
find the root by a marker (walk up to the folder that holds the marker) instead of picking a number of
levels; verify real access to the resource, not only a successful import.

**When not to use:** the module stayed in place and the tree depth did not change; an edit to the module's
contents. Nor directions, venues, catering or travel routes.

**Steps:**
1. Go through ALL copied files in one pass, not just the one that failed first: search all files of the
   moved set — all of its sources, whatever their language — for places where a path is computed from the
   location of the file itself (in Python, `grep -n "parents\[" <folder>/*.py`; in JavaScript/Node.js, search
   for `__dirname` and `import.meta.url`).
2. For every outward path, determine what it is computed from — the path of the file itself or its
   directory: going up N levels from the file and going up N levels from the folder it lives in give
   different depths (in Python, `Path(__file__).resolve().parents[1]` versus
   `HERE = Path(__file__).resolve().parent` + `HERE.parents[1]`).
3. Do not pick a number of levels; find the root by a marker — walk up to the folder with the marker (for
   example, a function that walks up the tree until it finds the marker directory), or take the directory from a
   list of candidates that exists (environment variable → inside the tool's own folder → next to it). Count
   levels only for the file's depth within its own package.
4. Keep the path rule in a single copy. Found a second copy — merge into one instead of syncing.
5. Verify real access to the resource (e.g., `RESOURCE_DIR.is_dir()`), not only a successful import.
6. For every "not found / not installed / skipping" branch, check: it fires when the path is right but the
   resource is missing; it does NOT fire when the path is wrong. The branch names the reason for skipping.
7. If the module resolution order changed — where the runtime looks for imported code and in what order it
   goes through candidate directories (in Python, `sys.path`; in JavaScript/Node.js, the chain of dependency
   directories up the tree and the resolution fields in the manifest) — find out which copy each module
   loads from, and check the outward paths exactly in that copy.
8. Add a regression test for the defect itself: the lookup function in this repository returns a directory
   that exists and contains the expected files (for a defect in module resolution order — a test that the
   right copy is loaded).

**How to check it worked:** the regression test is green on an existing directory (or on the right copy of
the module); the run actually reads the resource (e.g., a config file, a data directory); the stage that printed "not
installed" checks the resource on the correct layout.
