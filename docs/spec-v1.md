# Channel repo format, version 1

Each YouTube channel lives in its own Git repo. Agents write it; clients such as
life-os read a local clone and write only `videos/<video-id>/approvals.yaml`. This
page is the contract; `channel_format.load_channel_repo` is its reference reader.
Phase rules, checks, gates and transitions are the
[phase contract](phase-contract.md), part of this format.

## Layout

```text
<channel repo>/
├── .channel-format/
│   └── allowed_signers     # optional; approver public keys, written only by the owner
├── channel.yaml
├── prompts/                  # one prompt per phase, see Prompts
│   ├── <phase>.md
│   └── rework.md
└── videos/
    └── <video-id>/
        ├── video.yaml
        ├── approvals.yaml      # optional; written only by the client (life-os)
        └── <deliverables>      # topic.md, research.md, script.md, ...
```

Folders under `videos/` whose name starts with `.` are ignored. A missing `videos/`
folder means no videos. A working example is
[`tests/fixtures/channel-repo/`](../tests/fixtures/channel-repo/).

## Format version

Every file (`channel.yaml`, `video.yaml`, `approvals.yaml`) declares `format: 1`.
A missing `format` is a validation issue for that file; a different number is reported
as unsupported, never interpreted.

## IDs

- Channel, video, asset and brand IDs match `[A-Za-z0-9][A-Za-z0-9_-]*`: no dots,
  slashes or spaces.
- The channel `prefix` matches `[a-z0-9]+`, at most 8 characters.
- The global video id is `<prefix>.<video-id>`, for example `math.why-primes-matter`.
  A dot cannot appear in a prefix or a video id, so it splits unambiguously.
  `channel_format.global_video_id(prefix, video_id)` builds it and
  `channel_format.parse_global_video_id(text)` splits it; both raise `ValueError` on
  an invalid value. Uniqueness of prefixes across channels is the client's concern.

## `channel.yaml`

```yaml
format: 1                  # format version of the whole repo
prefix: math               # short channel prefix for global video ids
id: math-shorts
name: Math Shorts
brand:                     # name -> asset library ID, never a path
  logo: brand-logo-main
  narrator_voice: voice-narrator-warm
thresholds:                # phase -> threshold name -> value
  research:
    min_sources: 3
  script:
    min_duration_s: 240
    max_duration_s: 480
media_checks: manual       # manual | tool (ADR-0003)
```

- `format` is required, as in every file. The reader understands only `1`. Any other
  number is reported as `unsupported format version: <n>` and nothing else in the repo
  is read: the reader never guesses how another version is laid out.
- `brand` and threshold names are `snake_case`.
- `thresholds` keys must be phase IDs (below). Values are scalars: number, string or
  boolean. Which thresholds exist and what they mean is defined by the phase contract;
  missing values have no default here.
- `media_checks` selects how the media checks (`narration.duration_in_range`,
  `narration.no_long_silences`, `export.resolution`, `export.codec`,
  `export.duration_in_range`, `post_production.audio_levels`) run: `manual` (the
  owner's signed verdict, see `approvals.yaml`) or `tool` (ffprobe/ffmpeg,
  disabled for now: those checks fail with `tool mode is disabled`). It has no
  default: without it they fail with `missing media_checks in channel.yaml`. In
  `manual` mode `narration` and `export` are gated ([phase contract](phase-contract.md)).
- Unknown keys are rejected.

## `videos/<video-id>/video.yaml`

```yaml
format: 1
id: why-primes-matter      # = the folder name
title: Why prime numbers matter
phase: script_review       # current phase
state: awaiting_approval   # state of the current phase
deliverables:              # phase -> files in this folder
  topic_selection: [topic.md]
  script:
    - script.md
assets:                    # asset library IDs used by this video
  - diagram-prime-sieve
```

- `format` is required and must be `1`. Another number is reported as
  `unsupported format version: <n>` and only this video is skipped.
- `phase`: `topic_selection`, `research`, `script`, `script_review`, `storyboard`,
  `media`, `narration`, `animation`, `export`, `post_production`, `marketing`,
  `publication`, `post_publication`.
- `state`: `pending`, `in_progress`, `checks_failing`, `awaiting_approval`, `approved`,
  `rejected`.
- Deliverables are relative paths inside the video folder. Absolute paths, `..`,
  backslashes and files that do not exist (including symlinks leading outside the
  folder) are rejected.
- Assets are referenced only by library ID, never by path.
- Unknown keys are rejected.

## `videos/<video-id>/approvals.yaml`

Written only by the client. A missing file means no decisions yet.

```yaml
format: 1
records:
  - phase: script_review
    decision: rejected       # approved | rejected
    return_to: research      # required on rejection, forbidden on approval
    approver: owner@example.test
    commit: 3f1c2a9d4b5e6f708192a3b4c5d6e7f809a1b2c3   # approved deliverable commit
    at: "2026-12-01T10:00:00Z"                          # with a time zone
    reason: "The hook is weak.\nOpen with the sieve."    # required on rejection
```

`format` is `1`, with the same rule as `video.yaml`. `commit` is a full lowercase SHA-1 (40) or SHA-256 (64) hash.

`reason` is the owner's reason for a rejection: required on rejection, forbidden
on approval, non-empty after trimming, at most 500 characters. Several lines are
written as a double-quoted string with `\n` (the YAML subset has no block
scalars); newline and tab are the only control characters allowed (no ANSI
escapes). Like every field, it is part of the record and counts only if a signed
commit introduced the record whole (ADR-0002/0004). Rejections written before
`reason` existed are still read; `validate` and `check` report each one as
`records.<n>: a rejection needs reason`, and no reason is ever guessed.

An approval may carry the owner's verdicts on the phase's media checks when the
channel runs them in `manual` mode ([ADR-0003](adr/0003-manual-media-checks.md)):

```yaml
  - phase: export
    decision: approved
    approver: owner@example.test
    commit: 3f1c2a9d4b5e6f708192a3b4c5d6e7f809a1b2c3
    at: "2026-12-02T10:00:00Z"
    checks:                  # media check id -> verdict
      resolution:
        verdict: pass        # pass | fail
      codec:
        verdict: fail
        note: vp9, re-export  # optional
```

- `checks` is allowed only on `decision: approved` records, and its keys must be
  media checks of the record's phase.
- A verdict is part of its record: it counts only while the record is a valid
  approval (below), that is, signed whole by a pinned key and in force. A record
  edited later (a verdict changed or added) is a different record and counts only
  if its own commit is signed. A media check with no counted verdict is
  `pending`, never passing.

## `.channel-format/allowed_signers`

Reserved for format-level metadata; agents must not write `.channel-format/`.
The file is a Git allowed-signers file with one line per approver public key,
principal `channel-approver`, `namespaces="git"`. It is a convenience copy, never
the trust root: `channel-format verify <repo> --video ID --pin SHA256:…` (or
`CHANNEL_FORMAT_SIGNER_PINS`) uses only keys whose fingerprint is pinned, and with
none no approval counts. Its JSON also has `rejection`: the current signed
rejection (`phase`, `return_to`, `approver`, `at`, `reason`), that is, the latest
counted record when it is a rejection, else `null`; a current rejection without
`reason` is listed in `problems`. Trust model, limits and migration from
`.lifeos/allowed_signers`: [ADR-0002](adr/0002-agent-signature-trust.md).

## Agent rules

Agents working on a channel repo follow these rules:

- The channel repo is the only interface: read and push Git, nothing else.
- Write only `video.yaml` (`phase`, `state`, `deliverables`, `assets`) and the
  deliverable files of the phase you work on.
- Agents never write `approvals.yaml` or anything under `.channel-format/`.
- Advance a gated phase only on a valid signed, non-expired approval, as
  reported by `channel-format verify`; a phase without a gate is approved when
  all its checks pass.
- A missing threshold is a failing check, never a default.

An approval is valid when a commit reachable from `HEAD`, signed with a pinned key
([ADR-0002](adr/0002-agent-signature-trust.md)), introduced a `decision: approved`
record for the phase, and it is not expired: its `commit` equals the last commit
touching the phase's deliverables, and no later rejection returned the video to this
phase or an earlier one ([phase contract](phase-contract.md#approvals-and-rollback)).
`channel_format.prompts.AGENT_RULES` holds the list above; a test keeps both equal.

## Prompts

Every phase is done by the owner's agent from a prompt kept in the channel repo at
`prompts/<phase>.md`, one per phase. `prompts/rework.md` is the prompt for redoing a
gated phase the owner rejected. Prompts are agent-agnostic: they name no agent,
producer or client.

Prompts are Markdown with `{{name}}` placeholders (spaces inside the braces are
allowed). The client fills them:

| Placeholder | Value |
| --- | --- |
| `{{channel}}` | channel id and name |
| `{{video}}` | video id and title |
| `{{phase}}` | phase id |
| `{{deliverables}}` | the phase's deliverables from the phase contract |
| `{{thresholds}}` | the phase's thresholds from `channel.yaml` |
| `{{failing_checks}}` | checks that failed on the last run, with their reasons |
| `{{rework_reason}}` | the signed `reason` of the current rejection (rework prompt); `channel_format.verify.rework_reason(verdict)`, `None` when there is none to give |
| `{{agent_rules}}` | the agent rules above |

Values are inserted as is: `{{…}}` text inside a value, such as a `reason`, stays
literal and is not reported as a placeholder. Clients render a prompt once and never
render its output again.

`channel_format.prompts.render(template, values)` fills them and returns the text
plus the `unknown` placeholders (not in the table) and the `missing` ones (in the
table, without a value); both stay literal in the text. A value for a name outside
the table is a `ValueError`. `prompt_path(phase)` gives the path of a phase's prompt.

## Channel template

[`template/`](../template/) is a new, empty channel repo: `channel.yaml` with every
threshold the phase contract reads, an empty `videos/`, the base prompts and a README
for channel owners. Copy it to start a channel.

## Conformance

`channel-format validate <repo>` checks a whole channel repo against this spec:
`channel.yaml`, every `video.yaml` and `approvals.yaml` (schemas, `format: 1`, ids,
prefix, deliverable paths) and a prompt for every phase plus `prompts/rework.md`. It
prints JSON `{"valid": …, "problems": [{"where": …, "reason": …}]}` with every problem
and its repo-relative path, and exits 1 when there is any. It does not check the
contents of deliverables or run phase checks (`channel-format check`).
`channel_format.validate.validate_repo(root)` is the same check as a function.

Channel repos run it in CI on every push and pull request, for example:

```yaml
- run: uvx --from git+https://github.com/DevXoje/youtube-channel-format@<commit> channel-format validate .
```

## YAML subset

The files use a strict block subset of YAML, parsed by `channel_format.parse_yaml`
without extra dependencies: a top-level map, nested maps, block lists of scalars or
maps, flow string lists (`[a, b]`), scalars (null, booleans, numbers, quoted or plain
strings) and `#` comments. Indent with spaces. Flow maps, multi-line strings, anchors,
tags and duplicate keys are rejected (`MalformedYamlError`) instead of guessed. Quote
timestamps and strings that look like other types.

## Errors

Reading never raises. Each unreadable file becomes a `ReadIssue` with its repo-relative
path and a short reason, and only that file's entity is skipped:

- a missing or invalid `channel.yaml` leaves `channel` empty and the videos readable;
- an unsupported `format` leaves `channel` empty and reads no videos;
- a bad or unsupported-format `video.yaml` or `approvals.yaml` skips only that video;
- an entry of `videos/` that is not a folder or has an invalid id is an issue.
