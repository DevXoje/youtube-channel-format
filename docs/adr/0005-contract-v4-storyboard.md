# 0005. Phase contract v4: storyboard panels, opt-in per channel

Status: accepted (issue #32; owner chose option A: v4 is opt-in per channel).
Proposal: life-os `docs/product/storyboard-format-proposal.md`
(issue DevXoje/life-os#151).

## Context

Contract v4 adds `storyboard.json`, `images/<scene-id>.png`, three storyboard
checks and an approval that also binds the panel images. Channel repos written
under v3 have only `storyboard.md`.

Until now the library had one contract: `CONTRACT_VERSION` and `CONTRACT`
describe the latest version, older versions are frozen snapshots in
`docs/contracts/phase-contract.v<N>.json`, and no repo file names a contract
version. Applying v4 to every channel would make every existing storyboard fail
its checks until the agent writes `storyboard.json`.

## Decision

A channel opts in to v4 in `channel.yaml`:

```yaml
contract: 4   # optional; 3 or 4; absent means 3
```

- Each `CheckSpec` has `since`, the first contract version that runs it.
  `panels_match`, `panel_images` and `duration_in_range` of `storyboard` have
  `since: 4`. `checks_for(phase, channel)` returns the checks for the channel's
  version; `run_checks`, `evaluate`, `submit` and `approve` use it, so on a v3
  channel those checks are not run, not required and a result for them is an
  unknown check.
- On a v4 channel the storyboard approval binds `storyboard.md`,
  `storyboard.json` and the `images/` directory through a Git pathspec, listed in
  `video.yaml` or not. `channel.yaml` is not signed, so the binding is v4 when
  `channel.yaml` declares `contract: 4` at HEAD or at any earlier commit (judged
  like `Channel` reads it, so `4.0` counts): once a channel opts in, an agent
  that drops `contract` cannot shrink what an approval binds. Opting out of v4
  does not relax the binding.
  `contract` counts only in a regular file named exactly `channel.yaml`: a
  symlink or a case variant (found by a case-insensitive file system) keeps the
  channel on 3 with a read issue, so the checks and the history scan always read
  the same blob. On a v3 channel it binds only what `video.yaml` lists, as
  before.
- `CONTRACT_VERSION` is 4 and `phase-contract.v4.json` describes every check with
  its `since`; `phase-contract.v3.json` stays for reference. Other values of
  `contract` (1, 2, 5...) are rejected when reading `channel.yaml`: no other
  contract changes behavior per channel.
- `storyboard.md` stays on both versions and keeps feeding `script_coverage`,
  `scene_assets`, `media.assets_resolve` and `narration.scenes_covered`;
  `panels_match` keeps `storyboard.json` equal to it on v4.
- The channel template declares `contract: 4`, so new channels start on v4.

## Security

`storyboard.json` comes from a channel repo an agent can push to.

- Size caps before parsing: 1 MiB for `storyboard.json`, 5 MiB per image
  (`formats.read_capped`).
- JSON: duplicate keys, `NaN`/`Infinity`, deep nesting and integers out of float
  range are format errors, never crashes.
- Paths: a panel `id` is 1-64 characters of `[A-Za-z0-9_-]` and `image` must be
  exactly `images/<id>.png`, so no traversal reaches the file system. Reads of
  `storyboard.json` and panel images refuse any symlink below the video folder:
  the approval binds Git paths, and a symlink to an unbound file would let the
  content change without expiring it.

## Consequences

- Existing channels keep exactly their v3 checks and approvals.
- A channel moves to v4 by adding `contract: 4`, the two storyboard thresholds
  and `storyboard.json`. Adding `contract: 4` expires an in-force storyboard
  approval only if `storyboard.json` or `images/` changed after it was signed.
- Contract consumers (life-os) read `contract` from `channel.yaml` and the check
  `since` field instead of assuming every check applies.
