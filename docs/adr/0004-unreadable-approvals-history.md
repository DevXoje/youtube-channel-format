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

## Extension: deleted file and merges (owner decision on PR #24)

The security verification found two more laundering routes; the owner chose
to close both here.

1. **Deleted file.** If `approvals.yaml` is missing in the first parent and an
   earlier trusted commit already introduced records for that video, the
   chain breaks as with an unreadable file: the restoring commit introduces
   nothing. A first creation (no earlier trusted records) still compares
   against nothing. Covers delete-then-restore and moving a folder into place.
2. **Merges: strict variant chosen.** A merge commit never introduces records,
   signed or not; records count only from trusted non-merge commits.
   `--full-history` still reaches signed commits on merged branches, so they
   keep counting.
   - Rejected: "a signed merge introduces records only if a pinned signed
     commit on that branch introduced them". It needs per-branch provenance,
     duplicates what `--full-history` already does, and is more code to audit.
   - Cost: a record written while resolving a merge conflict does not count;
     the owner signs it again in a plain commit. life-os `record_decision`
     writes one signed non-merge commit pushed as a fast-forward
     (`lifeos/channels/writer.py`), so it is unaffected.

### Follow-up from the final security verification

- History is walked in `--topo-order`, so a signed commit is always processed
  after its ancestors; commit dates (which an agent controls) cannot reorder a
  restore before the signed records it restores.
- The deletion break is armed by any earlier trusted commit whose file had
  records, even if those records did not count (for example, signed right
  after a broken file). Content laundered through such a deletion stays
  uncounted. A trusted merge whose tree has records also arms it, though it
  still introduces nothing.
