# Phase contract for agent authors

Every video goes through 13 phases. This page tells an agent what each phase
must deliver, which checks decide whether it is done, which phases wait for the owner
and how a video moves between them. The data model of the channel repo is in
[spec-v1.md](spec-v1.md), which also holds the agent rules and prompts.

The contract is machine-readable:
[`docs/contracts/phase-contract.v5.json`](contracts/phase-contract.v5.json), generated
from `channel_format.contract.CONTRACT` (a test keeps both equal). Its `version` changes
whenever phases, checks, thresholds or gates change; read it instead of hard-coding the
table below.

Version 2 ([ADR-0003](adr/0003-manual-media-checks.md)) marks media checks
(`media: true`) and adds `gated_when_manual`: a phase with media checks is gated when
the channel sets `media_checks: manual`. Use
`channel_format.contract.gated(phase, channel)`.

Version 3 (#15) defines the deliverable formats per phase
([spec-v1.md](spec-v1.md#deliverable-formats-phase-contract-v4)) and changes:

- `animation.synced_to_narration` is a media check, so `animation` (8) is gated in
  manual mode, like `narration` (7) and `export` (9); `post_production` is always
  gated.
- New thresholds, no defaults: `script.structure` (`follows_structure`),
  `script.words_per_minute` (`duration_in_range`), `narration.silence_threshold_db`
  (`no_long_silences`) and `post_production.lufs_tolerance` (`audio_levels`). They
  replace the fixed -50 dB silence floor and ±1 LU tolerance; in manual mode they
  guide the owner's verdict.

Version 4 (#32, [ADR-0005](adr/0005-contract-v4-storyboard.md)) adds the
storyboard panels ([spec-v1.md](spec-v1.md#deliverable-formats-phase-contract-v4)).
It is **opt-in per channel**: only a channel whose `channel.yaml` declares
`contract: 4` gets the changes below; a channel without `contract` (or with
`contract: 3`) keeps the v3 storyboard checks; its approvals bind what those
checks read ([approvals](#approvals-and-rollback)).
Each check in the JSON has `since`, the first contract version that runs it;
use `channel_format.contract.checks_for(phase, channel)`.

- New `storyboard` deliverables: `storyboard.json` (required) and
  `images/<scene-id>.png` (optional per panel). `storyboard.md` stays unchanged.
- New `storyboard` checks: `panels_match`, `panel_images` and `duration_in_range`,
  with new thresholds `storyboard.min_duration_s` and `storyboard.max_duration_s`.
- The storyboard approval also binds `storyboard.json` and every file in
  `images/`: adding, changing or deleting any of them expires it.
- Agents declare the owner's drafts they apply with `Applied-Draft:` commit
  trailers ([agent rules](spec-v1.md#agent-rules)).

Version 5 (#50) moves the script source to `script.json` and is opt-in the same
way (`contract: 5`; the template starts there). Channels on 3 or 4 are unchanged.

- `script.json` (beats: `id`, `block`, `text`, `hold_s`) is the script source;
  `script.md` is generated with `channel-format script-md <video-folder>`, never
  edited by hand.
- `duration_in_range` and `follows_structure` read `script.json`; the duration
  reason is in `m:ss`. New check `script_md_matches` fails when `script.md`
  differs from the command's output.
- The script approval also binds `script.json`: changing it expires it.
- The storyboard prompt receives `{{owner_drafts}}` and `{{open_comments}}`.

Versions 1, 2, 3 and 4 stay in [`phase-contract.v1.json`](contracts/phase-contract.v1.json),
[`phase-contract.v2.json`](contracts/phase-contract.v2.json) and
[`phase-contract.v3.json`](contracts/phase-contract.v3.json) and
[`phase-contract.v4.json`](contracts/phase-contract.v4.json) for reference.

## Phases

| # | Phase ID | Deliverable | Checks (thresholds from `channel.yaml`) | Gate |
|---|---|---|---|---|
| 1 | `topic_selection` | `topic.md`: frontmatter topic, angle, audience | `required_fields`, `not_duplicate` | Human |
| 2 | `research` | `research.md`: `## Sources`, `## Claims` | `min_sources` (`min_sources`), `claims_cited` | — |
| 3 | `script` | `script.md`: `## <block>` headings | `duration_in_range` (`min_duration_s`, `max_duration_s`, `words_per_minute`), `follows_structure` (`structure`) | — |
| 4 | `script_review` | `review.md`: `## Findings` | `no_blocking_findings` | Human |
| 5 | `storyboard` | `storyboard.md`: `## <scene-id> (<block>)` plus `assets:`; `storyboard.json` panels; `images/<scene-id>.png` | `script_coverage`, `scene_assets`, `panels_match`, `panel_images`, `duration_in_range` | Human |
| 6 | `media` | assets in the library | `assets_resolve` | — |
| 7 | `narration` | `narration/<scene-id>.(wav\|mp3)` | `scenes_covered`, `duration_in_range` (`min_duration_s`, `max_duration_s`), `no_long_silences` (`max_silence_s`, `silence_threshold_db`) | Human when manual |
| 8 | `animation` | `renders/<scene-id>.mp4` | `synced_to_narration` (`max_sync_offset_ms`) | Human when manual |
| 9 | `export` | `export/final.mp4` | `resolution` (`resolution`), `codec` (`codec`), `duration_in_range` (`min_duration_s`, `max_duration_s`) | Human when manual |
| 10 | `post_production` | `post/final.mp4` plus `music.yaml` | `music_licensed`, `audio_levels` (`target_lufs`, `lufs_tolerance`) | Human |
| 11 | `marketing` | `marketing.yaml` plus thumbnail PNG | `length_limits` (`max_title_chars`, `max_description_chars`, `max_tags`), `valid_thumbnail` (`thumbnail`) | Human |
| 12 | `publication` | `publication.yaml` (`youtube_id`, `published_at`) | `video_id_recorded` | — |
| 13 | `post_publication` | metrics (planned, `POST_PUBLICATION_METRICS`) | coming soon | — |

## Thresholds

The checks run with `channel-format check`; see [phase-checks.md](phase-checks.md).

The format declares the checks; the channel owns their values under
`thresholds.<phase>.<name>` in `channel.yaml`. A threshold the channel does not define
makes its check fail with `missing threshold in channel.yaml: <phase>.<name>`. There are
no defaults. A declared check that reports no result fails as `not run`; a result for a
check the phase does not declare is an error.

## States and transitions

`pending → in_progress → checks_failing | awaiting_approval → approved`, plus `rejected`.

| From | Action | To |
|---|---|---|
| `pending`, `rejected`, `checks_failing` | start | `in_progress` |
| `in_progress` | submit, a check fails (pending counts as failing only without a gate) | `checks_failing` |
| `in_progress` | submit, all pass, no gate | `approved` |
| `in_progress` | submit, all pass, gated | `awaiting_approval` |
| `awaiting_approval` | owner approves (all checks pass, none pending) | `approved` |
| `awaiting_approval` | owner rejects, returns to phase P ≤ current | phase P, `rejected` |
| `approved` | advance | next phase, `pending` |

- A phase cannot start until the previous one is `approved`; for a phase without a gate,
  passing its checks is its approval.
- A gated phase cannot be approved while any of its checks fail or is pending (a
  manual media check without the owner's verdict).
- Any other transition is refused (`TransitionError`).

## Approvals and rollback

The client records owner decisions in `videos/<id>/approvals.yaml`. An
approval is bound to the commit hash of the deliverable it approved. A phase's
bound files are, on contract v3 and v4 alike (ADR-0005):

- the deliverables `video.yaml` lists for the phase;
- the fixed files its checks read (`CheckSpec.reads`, collected by
  `channel_format.contract.fixed_files`), listed or not: `topic.md`
  (topic_selection), `research.md`, `script.md`, `review.md` (script_review),
  `script.md` and `storyboard.md` (storyboard; on v4 also `storyboard.json` and
  `images/`), `storyboard.md` (media), `storyboard.md` and `narration/`
  (narration), `renders/` (animation), `export/` (export), `music.yaml` and
  `post/final.mp4` (post_production),
  `marketing.yaml`, `thumbnail.png` and the thumbnail `marketing.yaml` names
  (marketing), `publication.yaml`; a folder covers every file below it.

The listing can add bound files but never remove one: `video.yaml` is unsigned.
`video.yaml` itself is not bound, so advancing `phase`/`state` or relisting
expires nothing; a phase with no bound file has no approval in force.
Animation and export bind their whole folder (#48): relisting `export/final.mp4`
as `export/alt.mp4` keeps the approval only while nothing in `export/` changes,
and adding, changing or deleting any file there expires it and its verdicts.
A listed animation or export deliverable outside `renders/` or `export/` fails
`validate` with `deliverable <path> is outside <folder>/`.
The other videos' `topic.md`, read by `not_duplicate`, are bound by their own
videos' approvals, not this one.

- If a bound file changes later (the last commit touching them differs), the
  approval expires and the phase needs approval again.
- A rejection names `return_to`: the video goes back to that phase, and the approvals of
  that phase and every later phase expire.

`channel_format.contract.active_approvals(records, deliverable_commits)` computes the
approvals still in force.
