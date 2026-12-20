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
files the reader could not read. With `.git`, a video whose read files collide
with a Git tree entry at `HEAD` (same name after folding case and Unicode form,
[spec-v1.md](spec-v1.md#exact-regular-files)) fails with
`"problem": "tree entry <entry> collides with <path>"`. The library entry point is
`channel_format.checks.run_checks`.

Every check reads its thresholds from `channel.yaml`. A missing threshold fails the
check before anything runs: `missing threshold in channel.yaml: <phase>.<name>`.

## Media check modes

`channel.yaml` selects the mode of the media checks with `media_checks`
([ADR-0003](adr/0003-manual-media-checks.md)):

- `manual`: the result is the owner's verdict in the phase's approval, read only
  from an in-force approval as `channel-format verify` reports it, with the
  same pins (`--pin` or `CHANNEL_FORMAT_SIGNER_PINS`; without pins the signature
  check is off, [ADR-0006](adr/0006-unsigned-approvals.md)). `pass` passes; `fail`
  fails with `owner verdict: fail` plus `: <note>`; no verdict (including an
  uncommitted or expired approval and, with pins, an unsigned or unpinned one)
  is `pending: true`, reason `waiting for owner verdict`, and never passes.
- `tool`: disabled for now; each media check fails with `tool mode is disabled`
  and no tool runs. The tool implementations below are kept for when it is
  enabled (`run_checks(..., tools_enabled=True)`, tests only).
- Missing: each media check fails with `missing media_checks in channel.yaml`.

Thresholds are still required in every mode.

## Format checks

These checks read the deliverable formats of contract v4
([spec-v1.md](spec-v1.md#deliverable-formats-phase-contract-v4)) from fixed names
in the video folder and run no external tool. A missing deliverable fails with
`missing <file>`, a malformed one with its reason (for example
`topic.md has no frontmatter`, `scene s1 has no assets line`), a path leaving the
video folder with `<path> is outside the video folder`. Every file read (and every
file handed to `ffprobe`/`ffmpeg`) must be a regular file with exactly its name
([spec-v1.md](spec-v1.md#exact-regular-files)): otherwise the check fails with
`<path> is a symlink`, `<path> does not match the file name <actual>` or
`<path> is not a regular file`.

| Phase | Check | Reads | Fails with |
|---|---|---|---|
| `topic_selection` | `required_fields` | `topic.md` frontmatter | `missing fields in topic.md: <names>` |
| `topic_selection` | `not_duplicate` | `topic.md` of this and every other video | `same topic and angle as <video>` |
| `research` | `min_sources` | `research.md` | `<n> sources, need at least <min>` |
| `research` | `claims_cited` | `research.md` | `no claims in research.md` or `claims without a source: <claims>` |
| `script` | `follows_structure` | `script.md` | `missing blocks: <names>` or `blocks out of order, expected <structure>` |
| `script` | `duration_in_range` | `script.md` words | `estimated duration <s>s outside <min>-<max>s` |
| `script` | `follows_structure` (contract 5) | `script.json` beat blocks | as above |
| `script` | `duration_in_range` (contract 5) | `script.json` words ÷ `words_per_minute` × 60 + `hold_s` | `estimated duration <m:ss> outside <m:ss>-<m:ss>` |
| `script` | `script_md_matches` (contract 5) | `script.json`, `script.md` | `script.md does not match \`channel-format script-md\` output; regenerate it, never edit it by hand` |
| `script_review` | `no_blocking_findings` | `review.md` | `<n> blocking findings` |
| `storyboard` | `script_coverage` | `storyboard.md`, `script.md` | `blocks without a scene`, `scenes for unknown blocks`, `scenes do not follow the script order` |
| `storyboard` | `scene_assets` | `storyboard.md`, `AssetLibrary` | `unresolved assets: <ids>` |
| `storyboard` | `panels_match` (contract 4) | `storyboard.json`, `storyboard.md` | `missing storyboard.json`, `storyboard.json has <n> panels, storyboard.md has <m> scenes`, `panel <n> is <id> (<block>), storyboard.md has <id> (<block>)`, `panel <id> assets <ids> differ from storyboard.md: <ids>`, or the format error of `storyboard.json` |
| `storyboard` | `panel_images` (contract 4) | `storyboard.json`, `images/<scene-id>.png` | `missing images/<id>.png`, `images/<id>.png is not a PNG`, `images/<id>.png is larger than 5242880 bytes` |
| `storyboard` | `duration_in_range` (contract 4) | `storyboard.json` `duration_s` sum | `duration <s>s outside <min>-<max>s` |
| `media` | `assets_resolve` | `storyboard.md` scenes plus `video.yaml` assets, `AssetLibrary` | `unresolved assets: <ids>` |
| `narration` | `scenes_covered` | `storyboard.md`, `narration/<scene-id>.(wav\|mp3)` | `scenes without narration: <ids>` |
| `post_production` | `music_licensed` | `music.yaml` | `no tracks in music.yaml` or `tracks without a license: <titles>` |
| `marketing` | `length_limits` | `marketing.yaml` | `title chars <n>, max <m>; ...` |
| `marketing` | `valid_thumbnail` | `marketing.yaml` `thumbnail` (default `thumbnail.png`), PNG header | `thumbnail <w>x<h> smaller than <min>` or `is not 16:9` |
| `publication` | `video_id_recorded` | `publication.yaml` | `no youtube_id in publication.yaml` or `malformed youtube_id in publication.yaml` |

- `not_duplicate` compares with the videos passed as `run_checks(..., others=...)`,
  read from sibling folders; the CLI passes every video of the repo. A video whose
  `topic.md` cannot be read is skipped.
- `AssetLibrary` is a protocol with `resolves(asset_id) -> bool`; life-os implements
  it over its vault. The CLI has no library, so there `scene_assets` and
  `assets_resolve` fail with `no asset library provided`.

## Media checks in tool mode

| Phase | Check | Reads | Tool |
|---|---|---|---|
| `narration` | `duration_in_range` | sum of the phase deliverables (audio files) | `ffprobe` |
| `narration` | `no_long_silences` | each phase deliverable; silence is below `silence_threshold_db` | `ffmpeg` (`silencedetect`) |
| `animation` | `synced_to_narration` | no tool implementation: fails with `no tool implementation for this check` | none |
| `export` | `resolution`, `codec`, `duration_in_range` | the single phase deliverable (its video stream) | `ffprobe` |
| `post_production` | `audio_levels` | `post/final.mp4`; passes within `lufs_tolerance` LU of `target_lufs` | `ffmpeg` (`ebur128`) |

- Deliverables are the files listed for the phase in `video.yaml`. A phase with
  none fails with `no deliverables for <phase> in video.yaml`. `export` needs
  exactly one.
- A tool not on `PATH` fails the check with `tool not found: <tool>`. A tool that
  exits with an error fails it with `<tool> failed`.
- In manual mode, `silence_threshold_db` and `lufs_tolerance` guide the owner's
  verdict.

## Test fixtures (risk item 6)

The tool-mode media checks (`narration.duration_in_range`,
`narration.no_long_silences`, `export.*` and `post_production.audio_levels`)
have no deterministic fixtures. The tests in `tests/test_checks.py` replace
`ffprobe` and `ffmpeg` with canned output, so no test catches a change in the
real tools' output format or a wrong command line. The format checks are fully
deterministic (`tests/test_format_checks.py`).

Integration tests that run the real `ffprobe` and `ffmpeg` on small generated
fixtures are planned in #17: skipped with a warning when the tools are missing
locally, always run in CI with a pinned ffmpeg
([ADR-0001](adr/0001-python-uv-stack.md#consequences)).
