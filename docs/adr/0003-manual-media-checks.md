# 0003. Manual media checks recorded in signed approvals

Status: proposed (issue #20, part of #1). Awaiting the owner's OK before code.

## Context

Media checks read audio and video with `ffprobe`/`ffmpeg`. The owner decided
(life-os epic #72) that they have two paths: **manual**, where the owner gives
a verdict signed with the approval, and **tool**, which exists but stays
disabled for now. What counts as a passing check thus becomes signed input:
an agent can push to the channel repo, so a verdict must count only under the
same trust model as approvals (ADR-0002).

Media checks (from `docs/phase-contract.md`):

| Phase | Checks | Gate |
|---|---|---|
| `narration` | `duration_in_range`, `no_long_silences` | — |
| `export` | `resolution`, `codec`, `duration_in_range` | — |
| `post_production` | `audio_levels` | Human |

`narration` and `export` have no gate: today they never carry an approval.

## Decision

### 1. Mode: one channel-wide key

`channel.yaml` gets a top-level key `media_checks: manual | tool`. It selects
the mode of every media check above; non-media checks are unaffected.

- `tool`: each media check fails with `tool mode is disabled` without running
  any tool. The ffmpeg code stays, unreachable from `check`, until a later
  issue enables it.
- `manual`: the result comes only from a signed verdict (§3).
- Missing key: media checks fail with `missing media_checks in channel.yaml`,
  following the "no defaults" rule for thresholds. `template/channel.yaml`
  ships `media_checks: manual`. (Decision B below.)

Thresholds stay required in both modes: they tell the owner what to verify.

### 2. Where the verdict lives

Inside the approval record, under an optional `checks` map keyed by check id:

```yaml
format: 1
records:
  - phase: export
    decision: approved
    approver: owner@example.test
    commit: 3f1c2a9d4b5e6f708192a3b4c5d6e7f809a1b2c3
    at: "2026-12-01T10:00:00Z"
    checks:
      resolution: {verdict: pass}
      codec: {verdict: pass}
      duration_in_range: {verdict: fail, note: "4m02s, cut the outro"}
```

- Keys must be media checks of the record's phase; `verdict` is `pass` or
  `fail`; `note` is an optional string. Anything else is a schema error
  (`validate` reports it, unknown keys rejected).
- `checks` is allowed only on `decision: approved` records.
- For the non-gated phases `narration` and `export`, an `approved` record may
  exist only to carry `checks` (it must have `checks`); it does **not** add a
  gate: those phases still advance when all their checks pass. (Decision A.)

### 3. Signature, binding and expiry

Nothing new in the trust model; the verdict rides on the record:

- **Covered by the signature**: the record, `checks` included, is the unit
  `split_by_history` attributes to a commit. A record counts only if the
  commit that introduced it *exactly* (every field, `checks` included) is
  signed by a pinned key. A later commit that edits or adds a verdict to an
  existing record produces a different record, introduced by that later
  commit: unsigned or unpinned → ignored, and the original record is no
  longer present (removed), so neither counts. Regression tests pin both.
- **Bound to the approval in force**: `check` asks `verify_approvals` for the
  in-force record of the phase and reads `checks` only from it. Ignored,
  removed and superseded records contribute nothing.
- **Expiry**: the same as approvals: the record's `commit` must equal the last
  commit touching the phase's deliverables, and no later rejection returned
  the video to that phase or earlier. A new export file expires its verdicts.

### 4. Results

In manual mode, for each media check of the phase:

| In-force record has | Result |
|---|---|
| `verdict: pass` | pass |
| `verdict: fail` | fail, reason `owner verdict: fail` (+ `: <note>`) |
| no verdict, or no record in force | **pending**, never pass |

`CheckResult` gains a `pending` state (reason `waiting for owner verdict`),
which does not count as passing. `channel-format check` takes the clone and
pins like `verify` (`--pin`, `CHANNEL_FORMAT_SIGNER_PINS`); with no pins every
manual check is pending (fail closed). Enforcing "cannot approve with a
manual check unanswered" is the client's job (life-os).

## Consequences

- Spec v1, phase contract and phase-checks docs are updated with the schema
  and the modes; `format` stays `1` (additive, optional key).
- `check` now depends on Git and signature verification for media phases.
- Out of scope: shipping ffmpeg in any image; the life-os UI (life-os#76).

## Open decisions for the owner

- **A.** Verdicts for `narration`/`export` need a signed record although these
  phases have no gate. Proposed: an `approved` record carrying only `checks`,
  with no gate semantics. Alternative: put every media verdict in the
  `post_production` approval (fewer signatures, but narration and export
  stay pending until post-production).
- **B.** Missing `media_checks`: fail (proposed, "no defaults") vs default to
  `manual`.
