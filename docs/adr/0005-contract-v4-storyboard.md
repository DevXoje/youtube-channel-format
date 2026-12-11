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
  symlink or a case variant (found by a case-insensitive file system) is
  refused with a read issue and the channel is not read (so it stays on 3),
  and the checks and the history scan always read the same blob. On a v3
  channel the storyboard approval binds what its v3 checks read (see below).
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
  exactly `images/<id>.png`, so no traversal reaches the file system.
- Exact, regular files (general rule, owner decision on #32): every file of a
  phase read for checks or bound by an approval (the deliverables of every
  phase, `storyboard.md`, `storyboard.json`, `images/*`) and `channel.yaml` must
  be a regular file whose name matches byte for byte the name Git records, with
  no symlink on the way. The approval binds Git paths, compared exactly; a
  case-insensitive file system (macOS) would let the checks read
  `Images/s1.png` or `Storyboard.md` while the binding watched `images/` and
  `storyboard.md`, and a symlink to an unbound file would let the content
  change without expiring the approval. One shared helper,
  `channel_format.files`, decides it: it walks each part of the path, requires a
  directory entry with exactly that name (a case or Unicode-form variant is
  `<path> does not match the file name <actual>`), refuses a symlink at any part
  (`<path> is a symlink`) and anything but a regular file. The format readers
  (`formats`), the checks (including paths handed to `ffprobe`/`ffmpeg` and the
  other videos' `topic.md`), the repo reader (`channel.yaml`, listed
  deliverables) and `verify` use it, so what is read and what is bound are the
  same files. `verify` checks every bound path (including the whole `images/`
  tree) before reading its history: a phase that breaks the rule gets no commit,
  so no approval of it is in force, and the reason is in `problems`. Bound paths
  reach Git as `:(literal)` pathspecs.
- Folding Git tree entries (owner decision on #32, S5): the disk shows one
  directory entry for two tree entries that fold to one name, so a commit made
  with `git update-index --cacheinfo` (on any file system) could add
  `videoſ/<id>/storyboard.md`, `videos/why-primeſ-matter/storyboard.json` or
  `videos/<id>/imageſ/s1.png`; a case-insensitive checkout then shows its
  content under the exactly named bound path while the case-sensitive
  pathspecs watch only the original. `verify` reads `git ls-tree -r HEAD` once
  and `files.tree_collisions` compares every entry, part by part from the repo
  root, against each bound path and its folders after casefolding and Unicode
  normalization: any entry other than exactly that path leaves the phase with
  no commit (`<phase>: tree entry <entry> collides with <path>`). Names that are
  not UTF-8 are decoded with `surrogateescape`, so they never fold onto a bound
  path and never crash `verify`. `check` reads the working tree and never
  makes an approval count, but with `.git` it reports the same collisions (owner
  decision on #32, S7): it folds the tree at `HEAD` against every file the
  checked phase reads (`channel.yaml`, `video.yaml`, the phase's bound files
  and, for `topic_selection`, the other videos' `topic.md`) and fails the video with
  `"problem": "tree entry <entry> collides with <path>"`.
- Without `.git`, `verify` runs no Git command (the guard comes before the
  contract history scan) and behaves as before v4: no approval in force.

## Every approval binds what its checks read

Owner decision on #32 (S6, narrowed by L4: `video.yaml` is not bound), for v3
and v4 alike. Until now an approval bound only the deliverables `video.yaml`
lists (plus, on v4, the storyboard files). The listing is unsigned while the
checks open fixed names, so an agent could relist `script: [topic.md]`, edit
`script.md` and keep the script approval in force.

- Each `CheckSpec` declares `reads`: the fixed files of the video folder it
  opens besides the listing (`script_coverage` reads `script.md` and
  `storyboard.md`, `panel_images` reads `storyboard.json` and `images`, ...).
  `contract.fixed_files(phase, version)` is the union for the checks the
  contract version runs; `checks.bound_files` adds the listing and the
  thumbnail `marketing.yaml` names. `verify` binds exactly that for every phase
  listed in `video.yaml` or with a signed approval, so the listing can add
  bound files but never remove one. A test spies on the shared reader
  (`files.find_exact`) while every check runs and fails if a check opens a file
  that is not bound, so `reads` and the checks cannot drift apart.
- A phase binds the earlier phases' files its checks read: storyboard binds
  `script.md`; media binds `storyboard.md`; narration binds `storyboard.md` and
  `narration/`. Its checks passed against them, so a change re-opens the phase.
  The other videos' `topic.md` (read by `not_duplicate`) are not bound: they
  belong to their own videos and their own approvals.
- `video.yaml` is not bound (L4): the agent writes `phase`, `state`,
  `deliverables` and `assets` there as it advances, and advancing must expire
  nothing. Relisting `deliverables` therefore keeps an approval while no bound
  file changes. The `assets` that `media.assets_resolve` reads from it are not
  bound either (`media` has no gate). A phase with no bound file at all (for
  example `export` with nothing listed) gets no approval in force.
- This changes v3 behavior: a v3 approval now expires when a fixed file its
  checks read changes, even when it is not listed in `deliverables` (for
  example a storyboard approval when `script.md` changes, a script approval
  when an unlisted `script.md` changes). A v3 storyboard approval still ignores
  `storyboard.json` and `images/` unless they are listed (its checks never read
  them).
- Other behavior changes: an approval of a phase `video.yaml` does not list,
  which never counted before, now counts while its fixed files keep the
  approved commit; `verify` reports `problems` for every phase listed or
  approved, in phase order (before: listed phases, in listing order); `check`
  results may carry `problem` (tree collisions, S7).
- Flows that now expire an approval: editing an earlier phase's file that a
  later check reads (for example `script.md` after the storyboard approval, or
  `storyboard.md` after the narration approval), any change under
  `narration/` after the narration approval, and an unlisted `music.yaml`,
  `post/final.mp4`, `thumbnail.png` or named thumbnail after the
  post-production or marketing approval. Advancing, submitting, rework and
  relisting in `video.yaml` expire nothing.

## Consequences

- Existing channels keep their v3 checks; their approvals now also bind what
  those checks read (above).
- A channel moves to v4 by adding `contract: 4`, the two storyboard thresholds
  and `storyboard.json`. Adding `contract: 4` expires an in-force storyboard
  approval only if `storyboard.json` or `images/` changed after it was signed.
- Contract consumers (life-os) read `contract` from `channel.yaml` and the check
  `since` field instead of assuming every check applies.
