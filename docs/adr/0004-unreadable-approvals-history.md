# 0004. Unreadable approvals.yaml in history and invalid records

Status: accepted (issue #23; owner chose Option 2 for A3). Amends ADR-0002 §2
and ADR-0003 §4.

## Context

`split_by_history` counts a record when a trusted commit has it in
`approvals.yaml` and its first parent does not. `_records_at` returns `[]` for
an unreadable version (`src/channel_format/signing.py:39-45`).

- **A2 — laundering.** An unsigned commit edits records (verdict `fail` →
  `pass`, or adds an approval) and breaks the YAML. The owner's next signed
  commit repairs the file. Its parent reads as `[]`, so every record in the
  repaired file, laundered ones included, is attributed to the signed commit.
- **A3 — denial of service.** One invalid record (wrong phase or check) makes
  the whole file unreadable, so `check` says `unknown video`.

## Decision A2 (design, no owner choice needed)

An unreadable parent is a **break**: a trusted commit whose first-parent
`approvals.yaml` exists but cannot be read introduces **no** records.

Rejected alternative: diff against the last readable state before the break.
It still launders, because the unsigned edit happened between that state and
the repair; the trusted commit cannot be told apart from the laundered diff.

Consequences:

- Content introduced while the file was broken never counts; it shows as
  `unsigned`, so the owner sees it.
- Cost: records the owner legitimately adds in the repairing commit do not
  count either. The owner commits the repair alone, then adds or re-adds
  records in a later signed commit (remove + re-add if a record must count).
- A missing parent file (first creation) still compares against `[]`, as today.
- Regression tests: laundering of a verdict and of a plain approval.

## Decision A3: Option 2 (chosen by the owner)

**Option 1 — per-record tolerance.** Parse the file record by record; invalid
records are reported as problems and ignored, valid ones still read and go
through the signature split.
- Pro: one bad record cannot hide a video or its other approvals.
- Cost: more parsing code; the history split must apply the same per-record
  reading in every commit (consistent with A2: only an unparseable *file* is a
  break, an invalid *record* is just skipped). Slightly larger attack surface
  to review.

**Option 2 — whole-file rejection, reported.** Keep rejecting the whole file,
but `check` lists the video with a clear problem (`approvals.yaml unreadable:
<reason>`) and fails, instead of `unknown video`.
- Pro: minimal change, strictest fail-closed.
- Cost: an agent can still block a video's gate (now visible, not hidden)
  until the owner repairs it; with A2, the repair then needs a separate
  signed commit for new records.

**Chosen: Option 2.** `check` lists the video with `passed: false`, no
checks and `problem: "approvals.yaml unreadable: <reason>"`, and exits 1. It removes the hiding (the real harm of A3),
keeps the reading strict and the change small, and fits A2's rule that broken
content never counts. Option 1 is worth it only if agents commonly write
invalid records.
