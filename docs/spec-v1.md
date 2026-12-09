# Channel repo format, version 1

Each YouTube channel lives in its own Git repo. Agents write it; clients such as
life-os read a local clone and write only `videos/<video-id>/approvals.yaml`. This
page is the contract; `channel_format.load_channel_repo` is its reference reader.
Phase rules, checks and transitions are the phase contract, not this format.

## Layout

```text
<channel repo>/
├── .channel-format/
│   └── allowed_signers     # optional; approver public keys, written only by the owner
├── channel.yaml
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
```

- `format` is required, as in every file. The reader understands only `1`. Any other
  number is reported as `unsupported format version: <n>` and nothing else in the repo
  is read: the reader never guesses how another version is laid out.
- `brand` and threshold names are `snake_case`.
- `thresholds` keys must be phase IDs (below). Values are scalars: number, string or
  boolean. Which thresholds exist and what they mean is defined by the phase contract;
  missing values have no default here.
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
```

`format` is `1`, with the same rule as `video.yaml`. `commit` is a full lowercase SHA-1 (40) or SHA-256 (64) hash.

## `.channel-format/allowed_signers`

Reserved for format-level metadata; agents must not write `.channel-format/`.
The file is a Git allowed-signers file with one line per approver public key,
principal `channel-approver`, `namespaces="git"`. It is a convenience copy, never
the trust root: `channel-format verify <repo> --video ID --pin SHA256:…` (or
`CHANNEL_FORMAT_SIGNER_PINS`) uses only keys whose fingerprint is pinned, and with
none no approval counts. Trust model, limits and migration from
`.lifeos/allowed_signers`: [ADR-0002](adr/0002-agent-signature-trust.md).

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
