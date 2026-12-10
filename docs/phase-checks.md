# Phase checks

`channel-format check <repo> [--video ID] [--phase P] [--pin SHA256:…]` runs the checks of the
[phase contract](phase-contract.md) and prints JSON:

```json
{
  "results": [
    {"video": "why-primes-matter", "phase": "export", "passed": false,
     "checks": [{"check": "codec", "passed": false, "pending": false,
                 "reason": "owner verdict: fail: vp9, re-export"}]}
  ],
  "issues": []
}
```

Without `--video` it checks every video; without `--phase`, each video's current
phase. It exits `1` when any check fails or the video is unknown. `issues` lists
files the reader could not read. The library entry point is
`channel_format.checks.run_checks`.

Every check reads its thresholds from `channel.yaml`. A missing threshold fails the
check before anything runs: `missing threshold in channel.yaml: <phase>.<name>`.

## Media check modes

`channel.yaml` selects the mode of the media checks with `media_checks`
([ADR-0003](adr/0003-manual-media-checks.md)):

- `manual`: the result is the owner's verdict in the phase's approval, read only
  from a signed, in-force approval as `channel-format verify` reports it, with the
  same pins (`--pin` or `CHANNEL_FORMAT_SIGNER_PINS`). `pass` passes; `fail`
  fails with `owner verdict: fail` plus `: <note>`; no verdict (including no
  pins, an unsigned, unpinned or expired approval) is `pending: true`, reason
  `waiting for owner verdict`, and never passes.
- `tool`: disabled for now; each media check fails with `tool mode is disabled`
  and no tool runs. The tool implementations below are kept for when it is
  enabled (`run_checks(..., tools_enabled=True)`, tests only).
- Missing: each media check fails with `missing media_checks in channel.yaml`.

Thresholds are still required in every mode.

## Implemented checks (tool mode)

| Phase | Check | Reads | Tool |
|---|---|---|---|
| `media` | `assets_resolve` | `assets` of `video.yaml`, through an `AssetLibrary` | none |
| `narration` | `duration_in_range` | sum of the phase deliverables (audio files) | `ffprobe` |
| `narration` | `no_long_silences` | each phase deliverable; silence is below -50 dB | `ffmpeg` (`silencedetect`) |
| `export` | `resolution`, `codec`, `duration_in_range` | the single phase deliverable (its video stream) | `ffprobe` |
| `post_production` | `audio_levels` | the single phase deliverable; passes within ±1 LU of `target_lufs` | `ffmpeg` (`ebur128`) |

- Deliverables are the files listed for the phase in `video.yaml`. A phase with
  none fails with `no deliverables for <phase> in video.yaml`. `export` and
  `post_production` need exactly one.
- A tool not on `PATH` fails the check with `tool not found: <tool>`. A tool that
  exits with an error fails it with `<tool> failed`.
- `AssetLibrary` is a protocol with `resolves(asset_id) -> bool`; life-os implements
  it over its vault. The CLI has no library, so there `assets_resolve` fails with
  `no asset library provided`.
- The -50 dB silence floor and the ±1 LU loudness tolerance are fixed by this
  implementation (`SILENCE_NOISE_DB` and `LOUDNESS_TOLERANCE_LU`). They are not
  thresholds.

## Checks pending deliverable formats (#15)

Format v1 does not define the deliverable formats these checks read, so they
fail with `not defined by format v1` (after their thresholds are checked):
`topic_selection.required_fields`, `topic_selection.not_duplicate`,
`research.min_sources`, `research.claims_cited`, `script.duration_in_range`,
`script.follows_structure`, `script_review.no_blocking_findings`,
`storyboard.script_coverage`, `storyboard.scene_assets`,
`narration.scenes_covered`, `animation.synced_to_narration`,
`post_production.music_licensed`, `marketing.length_limits`,
`marketing.valid_thumbnail`, `publication.video_id_recorded`.

## Test fixtures (risk item 6)

The media checks (`narration.*`, `export.*` and `post_production.audio_levels`)
have no deterministic fixtures. The tests in `tests/test_checks.py` replace
`ffprobe` and `ffmpeg` with canned output, so no test catches a change in the
real tools' output format or a wrong command line. `assets_resolve` and the
pending checks are fully deterministic.
