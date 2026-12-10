# Phase contract for agent authors

Every video goes through 13 phases. This page tells an agent what each phase
must deliver, which checks decide whether it is done, which phases wait for the owner
and how a video moves between them. The data model of the channel repo is in
[spec-v1.md](spec-v1.md), which also holds the agent rules and prompts.

The contract is machine-readable:
[`docs/contracts/phase-contract.v2.json`](contracts/phase-contract.v2.json), generated
from `channel_format.contract.CONTRACT` (a test keeps both equal). Its `version` changes
whenever phases, checks, thresholds or gates change; read it instead of hard-coding the
table below.

Version 2 ([ADR-0003](adr/0003-manual-media-checks.md)) marks media checks
(`media: true`) and adds `gated_when_manual`: a phase with media checks is gated when
the channel sets `media_checks: manual`. Today that makes `narration` (7) and `export`
(9) gated in manual mode; `post_production` is always gated. Use
`channel_format.contract.gated(phase, channel)`. Version 1 stays in
[`phase-contract.v1.json`](contracts/phase-contract.v1.json) for reference.

## Phases

| # | Phase ID | Deliverable | Checks (thresholds from `channel.yaml`) | Gate |
|---|---|---|---|---|
| 1 | `topic_selection` | `topic.md` (topic, angle, audience) | `required_fields`, `not_duplicate` | Human |
| 2 | `research` | `research.md` plus sources | `min_sources` (`min_sources`), `claims_cited` | — |
| 3 | `script` | `script.md` | `duration_in_range` (`min_duration_s`, `max_duration_s`), `follows_structure` | — |
| 4 | `script_review` | `review.md` with findings | `no_blocking_findings` | Human |
| 5 | `storyboard` | `storyboard.md`, one scene per script block | `script_coverage`, `scene_assets` | Human |
| 6 | `media` | assets in the library | `assets_resolve` | — |
| 7 | `narration` | audio per scene | `scenes_covered`, `duration_in_range` (`min_duration_s`, `max_duration_s`), `no_long_silences` (`max_silence_s`) | Human when manual |
| 8 | `animation` | render per scene | `synced_to_narration` (`max_sync_offset_ms`) | — |
| 9 | `export` | final video | `resolution` (`resolution`), `codec` (`codec`), `duration_in_range` (`min_duration_s`, `max_duration_s`) | Human when manual |
| 10 | `post_production` | video with SFX and music | `music_licensed`, `audio_levels` (`target_lufs`) | Human |
| 11 | `marketing` | title, description, tags, thumbnail | `length_limits` (`max_title_chars`, `max_description_chars`, `max_tags`), `valid_thumbnail` (`thumbnail`) | Human |
| 12 | `publication` | YouTube video ID | `video_id_recorded` | — |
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
approval is bound to the commit hash of the deliverable it approved:

- If the deliverable changes later (its current commit differs), the approval expires and
  the phase needs approval again.
- A rejection names `return_to`: the video goes back to that phase, and the approvals of
  that phase and every later phase expire.

`channel_format.contract.active_approvals(records, deliverable_commits)` computes the
approvals still in force.
