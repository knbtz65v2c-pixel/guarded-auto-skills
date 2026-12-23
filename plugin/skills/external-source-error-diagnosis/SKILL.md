---
name: external-source-error-diagnosis
description: Diagnose a persistent error from an external data API as a property of the data, not an outage — bisect the request size, detect end of history, keep a registry of absent data, fall back to another source only with a passport. Use when a source answers 500 or 400 again and again and a column silently never appears in the stored data.
---

# A persistent external API error as a property of the data

**When to use:** an external source systematically answers a repeated request with an error (500, 400);
a column never appears for some objects or time resolutions while the loader prints "updated";
a request for data that is absent repeats on every cycle.
Typical requests: the weather API keeps returning 500; the endpoint fails only for some station ids; loader says updated but the field is empty; how far back does the history go; the same failing request is retried every cycle; shrink the limit until the request succeeds; mark this station as unavailable at the provider; fill the gap from another provider

Here a passport is a record of where a substituted value came from, kept in the data next to it (a column such as `<field>_src`).

**When not to use:** a one-off network failure that went away on retry; an error in your own code that
parses the response — there the cause is not in the source's data.

**Steps:**
1. Before any retries, write down a hypothesis (e.g., "the failure will start around the length of the
   object's history").
2. Bisect the request's size parameter (e.g., `limit`) with live requests: find the boundary where the
   response turns into an error, and compare it with the length of the history.
3. Send a live request of the minimal size (e.g., `limit=1`) and keep the full response text — use the
   text to tell three cases apart: no data at all, no such object, end of history. For example:
   - an error on the minimal request while nothing has been collected yet — the source has no data at all;
   - an error saying "object does not exist" — raise immediately, no bisection;
   - an error saying "invalid range" after data has already been collected — end of history, exit with
     what was collected.
4. In the fetcher:
   - on 500, halve the request size and retry;
   - reached 1 and got 500 again — exit with what was collected instead of throwing;
   - after a success, restore the request size (otherwise the history is pulled one record at a time);
   - compare the length of the response with the REQUESTED size;
   - do not silence other codes (429, a schema change) by shrinking the request size.
5. Represent permanent absence as a named exception type (with separate subtypes for "no history at the
   source" and "not supported at the source"), not by parsing the error string.
6. Registry of absent data (the source's coverage file): read it BEFORE the request. The right to "not ask"
   belongs only to an entry with its own date and criterion — two observations separated by at least a minimum interval
   set as a constant (the criterion is recorded in the entry as a label), or "object absent at the source". Until confirmed, it is a
   candidate and the object is not usable. Re-check once per a re-check period constant; if data arrives,
   clear the absence mark with the registry's function for removing an entry, not by editing its file by hand; write the registry under `flock`.
7. Substitute a value from another source only for a named absence and with the source recorded in the
   data (a column such as `<field>_src`). A transient failure — a NaN row and an entry in a log of failed
   requests; the regular retry will fill it.
8. A test of this behaviour redirects the path of the stored data in the module the tested code actually
   uses (if the process loads its own copy of the loading module, redirect the path exactly there) and
   compares md5 of the live files before and after. A test must not write to live state: the paths it writes are overridden,
   the temporary path is set before the module is imported, and the test separately asserts that the live
   file did not change.

**How to check it worked:** the column appeared in the file for the repaired series; an object with no data
has a registry entry with a date and a criterion, and the request no longer goes out on every cycle; the
tests that a repeated request is refused and that a substituted value carries its source pass; md5 of
the live files did not change after the tests ran.
