# 0005. Phase contract v4: storyboard panels and how v3 and v4 coexist

Status: accepted (issue #32). Proposal: life-os
`docs/product/storyboard-format-proposal.md` (issue DevXoje/life-os#151).

## Context

Contract v4 adds `storyboard.json`, `images/<scene-id>.png`, three storyboard
checks and an approval that also binds the panel images. Channel repos written
under v3 have only `storyboard.md`.

The library has one contract: `CONTRACT_VERSION` and `CONTRACT` describe the
latest version. Older versions exist only as frozen snapshots in
`docs/contracts/phase-contract.v<N>.json`. v2 and v3 shipped the same way, and
neither `channel.yaml` nor `video.yaml` names a contract version.

## Decision

Keep that pattern. v4 replaces v3 in code; `phase-contract.v3.json` stays for
reference. No per-repo contract selection is added.

- `channel-format check` on a v3 storyboard reports `panels_match`,
  `panel_images` and `duration_in_range` failing (`missing storyboard.json`, or
  `missing threshold in channel.yaml: storyboard.min_duration_s`). The failure
  names the fix: write `storyboard.json` and add the thresholds. Nothing else in
  the repo becomes invalid; `load_channel_repo` and `verify` accept it unchanged.
- `storyboard.md` stays and keeps feeding `script_coverage`, `scene_assets`,
  `media.assets_resolve` and `narration.scenes_covered`. `storyboard.json` is
  read only by the new checks, and `panels_match` keeps both files equal, so
  downstream phases do not change.
- The storyboard approval binds `storyboard.md`, `storyboard.json` and the
  `images/` directory through a Git pathspec, whether or not `video.yaml` lists
  them. Approvals of v3 storyboards stay in force until one of those paths
  changes.
- Readers that must show v3 repos (life-os) fall back to `storyboard.md` when
  `storyboard.json` is absent; that is a client concern, not a format rule.

## Security

`storyboard.json` comes from a channel repo an agent can push to.

- Size caps before parsing: 1 MiB for `storyboard.json`, 5 MiB per image
  (`formats.read_capped`).
- JSON: duplicate keys, `NaN`/`Infinity` and deep nesting are format errors,
  never crashes.
- Paths: a panel `id` is 1-64 characters of `[A-Za-z0-9_-]` and `image` must be
  exactly `images/<id>.png`, so no traversal reaches the file system. Reads of
  `storyboard.json` and panel images refuse any symlink below the video folder:
  the approval binds Git paths, and a symlink to an unbound file would let the
  content change without expiring it.

## Consequences

- A channel moves to v4 by writing `storyboard.json` and the two thresholds;
  until then its storyboard phase cannot pass its checks.
- A v4 contract consumer that hard-coded `version == 3` must update.
