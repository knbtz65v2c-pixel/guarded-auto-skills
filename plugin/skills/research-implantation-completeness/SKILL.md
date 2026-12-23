---
name: research-implantation-completeness
description: Bring research results into the production system (logic, checks, thresholds) completely and justify the fallback for objects without calibration. Use when research has produced several applicable results, some objects have no threshold of their own, the report says "safe", or a new core replaces the old one.
---

# Completeness of bringing research results into production

**When to use:** research has produced several applicable results and they are being brought into the production
system; some objects (items, cells, regimes) remain without their own calibration; a new core or subsystem is
being built in place of an old one.
Typical requests: wire the research results into the production system; only one of three findings got implemented; some items have no calibrated threshold; which default to use for uncalibrated objects; the report claims it is safe; the new core replaces the old subsystem; carry the per-object thresholds into the checks; a fallback that is no worse than before

**When not to use:** a result that has been decided not to bring in; a change that does not alter the production
system's behaviour.

**Steps:**
1. List all applicable research results in a table: result → brought in / not → reason. Rule: research with
   several applicable results is brought in full; whatever is not brought in is listed with its reason.
2. Bring them all in; list what was not brought in explicitly in the report, with the reason.
3. **Fallback for objects without calibration.** Name it explicitly and compare it with the best available
   validated option (for example, the aggregate threshold of the same research), not with the state before
   the change. Keep priority for the object's own value; in the output show the source of the value
   (the object's own value or the shared one).
4. Read your own report: every "safe", "not critical", "no worse than before" — ask "relative to what?" and
   compare by number.
5. **New core or subsystem** — a checklist of "which past findings apply to it" (a list of recorded past findings). Do not
   silently inherit decisions made about another system.
6. **A restriction of a finding's scope** (e.g., "specific to X") is recorded only on the basis of a test. If the
   scope was not tested — test it, do not exclude it.
7. Implementation convenience (e.g., acting at the one place in the code where logging is simplest) is not an
   argument against a validated structure.
8. If the change introduces waiting for an event within a window (e.g., acting only once a condition appears
   within the window) — name a deadline fallback: when the window expires, the action is performed by an
   unconditional method that is always available (in alerting — sending on timeout); otherwise the misses become
   hidden selection.

**How to check it worked:** the output shows the source of the parameter for every object; the number of objects
on the fallback and the comparison of the fallback with the best option are given as numbers; the report contains
a list of what was not brought in, with reasons.
