---
name: measure-corpus-norm
description: Answer a question about the norm with a census of a corpus using your own script, not a quote from a guide or blog — selection rule before counting, distribution with quartiles. Use when asked what the norm is, how much is usual, how many X there should be, how others do it — length, share, counts in code, texts or data.
---

# Measure the norm on a corpus, do not quote it

**When to use:** a question like "what is the norm", "how many X should there be", "how do others do
it" (e.g., "how long are functions usually", "how many tests per module") — especially where a
popular number from guides or blogs exists. Such a number has usually never been measured by anyone:
it is copied from one source to the next.
Typical requests: what is a typical function length; how many tests per module is normal; what is the median commit message length; what share of comment lines is usual in code; is my number above average compared with others; benchmark against open-source repositories; the guide says the ideal is 20 lines, is that true; quartiles across a sample of projects

**When not to use:** a norm set by a contract or regulation (a provider's limit, a platform requirement) — it is not measured, it is read; a question about a cause rather than a norm. Nor law, medicine, child growth or nutrition norms.

**Steps:**

1. **Declare the corpus selection rule BEFORE counting** (kind of project, language, generated or
   vendored copies, service files) and write it down. The first run is almost always dirty; a rule
   written afterwards fits the composition to the answer.
2. **Collect the available corpus.** Download it, or export it from where it lives if it is not
   online.
3. **Run over the corpus the same script** that measured your own object (if there is no object of
   your own — one and the same script over every unit of the corpus). Your metric on someone else's
   object and their metric on yours is not a comparison.
4. **Show the distribution with quartiles,** not a single number.
5. **Check for impossible values.** A zero where none can be is almost always a format convention,
   not a property of the object: e.g., zero tests in projects that surely have tests, because the
   matcher looked for `test_` while the corpus uses `spec`. Find the cause before computing the
   total.
6. **Name what the corpus does not cover.** The freely available corpus may be older or selected
   differently than the peers you compare against; peers that are not openly available are not
   measured at all.

This is a census, not a detector: a share, a count, a length cannot be miscalibrated, they can only
be mis-collected. So the protection is a composition declared in advance and a check for impossible
values.

**How to check it worked:** the selection rule was written down before the median was computed; your
own object and the corpus were measured by one script; the answer shows a distribution with
quartiles; there are no unexplained zeros; what the corpus does not cover is named.
