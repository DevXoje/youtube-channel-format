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
│   └── allowed_signers     # optional; approver public keys, read only with pins (ADR-0006)
├── channel.yaml
├── prompts/                  # one prompt per phase, see Prompts
│   ├── <phase>.md
│   └── rework.md
└── videos/
    └── <video-id>/
        ├── video.yaml
        ├── approvals.yaml      # optional; written only by the client (life-os)
        ├── images/             # storyboard panel images, <scene-id>.png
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
contract: 5                # optional; phase contract opt-in, 3, 4 or 5, absent = 3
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
- `channel.yaml` must be a regular file with exactly that name (see
  [Exact, regular files](#exact-regular-files)): a symlink or a variant such as
  `Channel.yaml` is reported (`channel.yaml is a symlink`,
  `channel.yaml does not match the file name Channel.yaml`) and not read.
- `thresholds` keys must be phase IDs (below). Values are scalars: number, string or
  boolean. Which thresholds exist and what they mean is defined by the phase contract;
  missing values have no default here.
- `media_checks` selects how the media checks (`narration.duration_in_range`,
  `narration.no_long_silences`, `export.resolution`, `export.codec`,
  `export.duration_in_range`, `post_production.audio_levels`) run: `manual` (the
  owner's verdict, see `approvals.yaml`) or `tool` (ffprobe/ffmpeg,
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
  folder) are rejected, and so is a deliverable that breaks the
  [exact, regular file rule](#exact-regular-files) (for example
  `deliverable script.md is a symlink`).
  An `animation` deliverable must live below `renders/` and an `export` one
  below `export/`, the folders their approvals bind; otherwise `validate`
  reports `deliverable <path> is outside <folder>/`.

### Exact, regular files

Every file of a phase that the checks read or an approval binds (the
deliverables of every phase, `storyboard.md`, `storyboard.json`, `images/*`,
`renders/*`, `export/*`) and
`channel.yaml` must be a regular file whose path matches, byte for byte, the name
the reader asks for, which is the name Git records: each part of the path must be
a directory entry with exactly that name, so a case-insensitive file system never
opens `Storyboard.md` for `storyboard.md`, and no part may be a symlink. A file
that breaks the rule is refused with `<path> is a symlink`,
`<path> does not match the file name <actual>` (a case or Unicode-form variant)
or `<path> is not a regular file`. The reader, the checks and `verify` all use
one helper (`channel_format.files`), so what is read and what is bound are
always the same files; `verify` leaves a phase whose bound files break the rule
with no approval in force and lists `<phase>: <problem>` in `problems`.
The disk alone cannot show every variant: on a case-insensitive file system two
Git tree entries that fold to one name (`images/` and `imageſ/`; `ſ` casefolds
to `s`) share one directory entry, holding the content of either. `verify`
therefore also reads the Git tree at `HEAD` from the repo root and, part by
part, folds (case and Unicode form) every entry against each bound path and its
folders (`videos`, `videos/<id>`, ...): an entry other than exactly that path,
such as `videoſ/<id>/script.md` or `videos/<id>/imageſ/s1.png`, leaves the
phase with no approval in force with `<phase>: tree entry <entry> collides with
<path>`. A folding video folder is a folder of every phase's bound paths, so it
affects every phase. `check` reads the working tree, but with `.git` it folds
the same way the Git tree at `HEAD` against every file the checked phase reads
(`channel.yaml`, `video.yaml`, the phase's bound files and, for
`topic_selection`, the other videos' `topic.md`): a collision fails the video with
`"problem": "tree entry <entry> collides with <path>"` (several joined by `; `).
Without `.git` it runs no Git command. The binding alone decides whether an
approval counts.
- Assets are referenced only by library ID, never by path.
- Unknown keys are rejected.

## Deliverable formats (phase contract v4)

Each phase writes its deliverables in the video folder with these names and formats;
the phase checks read them ([phase-checks.md](phase-checks.md)). A missing or
malformed deliverable fails the checks that read it.

| Phase | Deliverable |
|---|---|
| `topic_selection` | `topic.md` |
| `research` | `research.md` |
| `script` | `script.md` |
| `script_review` | `review.md` |
| `storyboard` | `storyboard.md`, `storyboard.json`, `images/<scene-id>.png` (optional) |
| `media` | assets in the library, named by the storyboard scenes and `video.yaml` |
| `narration` | `narration/<scene-id>.(wav\|mp3)`, one per storyboard scene |
| `animation` | `renders/<scene-id>.mp4`, one per scene |
| `export` | `export/final.mp4`, the final video declared as the phase deliverable |
| `post_production` | `post/final.mp4` plus `music.yaml` |
| `marketing` | `marketing.yaml` plus the thumbnail |
| `publication` | `publication.yaml` |

- `topic.md`: frontmatter with required fields `topic`, `angle`, `audience`; body
  free notes. A duplicate is another video of the same channel with the same `topic`
  and the same `angle` (compared case-insensitive, trimmed, whitespace collapsed).
  The same topic with a different angle is allowed.

  ```markdown
  ---
  topic: Prime numbers
  angle: Why they keep the internet safe
  audience: Curious teenagers
  ---
  Free notes.
  ```

- `research.md`: `## Sources` with lines `- [S<n>] <reference>`; `## Claims` with
  lines `- claim: <text> [S<n>]...`. A source is any reference (URL or bibliographic
  citation). `min_sources` counts distinct `[S#]` source lines; `claims_cited`
  passes when every claim cites at least one existing source id, and fails when
  there is no `## Claims` section or no claim in it.

  ```markdown
  ## Sources
  - [S1] https://example.org/primes
  - [S2] Hardy & Wright, An Introduction to the Theory of Numbers
  ## Claims
  - claim: There are infinitely many primes [S2]
  ```

- `script.md`: blocks are `## <block>` headings. `follows_structure` passes when
  every block of the threshold `script.structure` (ordered list of block names)
  appears and in that order; extra blocks are allowed. A repeated block counts at
  its first appearance. Estimated duration = words
  (headings excluded) ÷ `script.words_per_minute` × 60, compared with
  `min_duration_s`/`max_duration_s`.
- `review.md`: `## Findings` with lines `- [blocking] …`, `- [major] …`,
  `- [minor] …`. `no_blocking_findings` passes when there is no `[blocking]`
  finding (major and minor do not block).
- `storyboard.md`: each scene is `## <scene-id> (<script block>)` followed by a line
  `assets: a, b`. `script_coverage` passes when every block of `script.md` has at
  least one scene and the scenes follow the order of the script blocks; a scene
  naming a block that is not in `script.md` fails it.
  `scene_assets` passes when every asset named by a scene exists in the channel
  asset library. `media.assets_resolve` checks the union of the assets named by the
  storyboard scenes and the assets listed in `video.yaml`.

  ```markdown
  ## s1 (hook)
  assets: brand-logo-main, diagram-prime-sieve
  ```

- Only on channels that declare `contract: 4` in `channel.yaml`
  ([ADR-0005](adr/0005-contract-v4-storyboard.md)); a channel without it, or with
  `contract: 3`, keeps `script_coverage` and `scene_assets` only and its storyboard
  approval binds what those read (`script.md`, `storyboard.md`) and the
  deliverables `video.yaml` lists ([approvals](#agent-rules)).
  `storyboard.json` holds the panels of `storyboard.md`, in video
  order: `{"panels": [{...}]}`. Each panel has `id` (1-64 characters of
  `[A-Za-z0-9_-]`), `block`, `narration` (strings), `duration_s` (a positive
  number, required on every panel) and `assets` (list of asset IDs); optional
  `shot`, `caption`, `notes` (strings), `transition` (`cut`, `fade` or `dissolve`)
  and `image`, which must be exactly `images/<id>.png`. Unknown keys, duplicate
  keys, duplicate panel IDs and `NaN`/`Infinity` are rejected; the file is at most
  1 MiB. `panels_match` passes when the panels have the same IDs, blocks, order and
  assets as the scenes of `storyboard.md`. `panel_images` passes when every `image`
  is a PNG of at most 5 MiB inside the video folder; `storyboard.json`, `images/`
  and the images follow the [exact, regular file rule](#exact-regular-files), so
  the approval binding sees every change.
  `duration_in_range` passes when the sum of `duration_s` is within
  `storyboard.min_duration_s`..`storyboard.max_duration_s`.

  ```json
  {"panels": [{"id": "s1", "block": "hook", "shot": "close-up",
    "caption": "A sunflower head", "narration": "Count the spirals.",
    "duration_s": 6.5, "transition": "cut", "image": "images/s1.png",
    "assets": ["brand-logo-main"], "notes": ""}]}
  ```

  On contract 4 the storyboard approval also binds `storyboard.json` and every
  file in `images/`, listed in `video.yaml` or not.

- Narration: `scenes_covered` passes when every storyboard scene has a narration
  file. Duration and silences remain manual media checks. Animation:
  `synced_to_narration` is a manual media check, so `animation` is gated in manual
  mode.
- `music.yaml`: a `tracks:` list with `title`, `source`, `license` per track;
  `music_licensed` passes when every track has a non-empty license, and fails when
  `tracks` is empty or absent.

  ```yaml
  tracks:
    - title: Morning Bed
      source: https://example.org/music/morning-bed
      license: CC-BY 4.0
  ```

- `marketing.yaml`: `title`, `description`, `tags` (list), `thumbnail` (path,
  default `thumbnail.png`). `length_limits` checks `max_title_chars`,
  `max_description_chars` and `max_tags`. `valid_thumbnail` reads the PNG header
  width and height (no ffmpeg): it passes when both are at least the `thumbnail`
  threshold (for example `1280x720`) and the ratio is 16:9.
- `publication.yaml`: `youtube_id` (11 characters of `[A-Za-z0-9_-]`) and
  `published_at` (ISO 8601). `video_id_recorded` passes when `youtube_id` is present
  and well formed.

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
escapes). Like every field, it is part of the record and counts only if a commit
introduced the record whole, signed by a pinned key when the signature check is
on (ADR-0002/0004/0006). Rejections written before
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
  approval (below), that is, introduced whole by a commit (signed by a pinned key
  when the signature check is on) and in force. A record edited later (a verdict
  changed or added) is a different record and counts only through its own
  commit. A media check with no counted verdict is
  `pending`, never passing.

## Signature check and `.channel-format/allowed_signers`

The signature check of approvals is **off by default**
([ADR-0006](adr/0006-unsigned-approvals.md)): `channel-format verify <repo>
--video ID` with no pin counts every record that a commit reachable from `HEAD`
introduced, with the same history and expiry rules, and reads no key file. A
channel repo needs no `.channel-format/allowed_signers`. The JSON says
`"signature_check": false`.

Giving at least one pin (`--pin SHA256:…` or `CHANNEL_FORMAT_SIGNER_PINS`) turns
the check on (`"signature_check": true`): only records introduced by a commit
signed with a pinned key count. The keys come from
`.channel-format/allowed_signers`, reserved for format-level metadata (agents
must not write `.channel-format/`): a Git allowed-signers file with one line per
approver public key, principal `channel-approver`, `namespaces="git"`. It is a
convenience copy, never the trust root: only keys whose fingerprint is pinned are
used, and with none (no file, every key unpinned) no approval counts. Trust
model, limits and migration from `.lifeos/allowed_signers`:
[ADR-0002](adr/0002-agent-signature-trust.md).

In both modes the JSON also has `rejection`: the current rejection (`phase`,
`return_to`, `approver`, `at`, `reason`), that is, the latest counted record
when it is a rejection, else `null`; a current rejection without `reason` is
listed in `problems`.

## Agent rules

Agents working on a channel repo follow these rules:

- The channel repo is the only interface: read and push Git, nothing else.
- Write only `video.yaml` (`phase`, `state`, `deliverables`, `assets`) and the
  deliverable files of the phase you work on.
- Agents never write `approvals.yaml` or anything under `.channel-format/`.
- Advance a gated phase only on a valid, non-expired approval, as
  reported by `channel-format verify`; a phase without a gate is approved when
  all its checks pass.
- A missing threshold is a failing check, never a default.
- When you apply the owner's drafts, declare each applied draft ID in the
  commit message with one `Applied-Draft: <draft-id>` trailer per draft;
  a draft you do not declare stays pending.

An approval is valid when a commit reachable from `HEAD` introduced a
`decision: approved` record for the phase (that commit signed with a pinned key
only when the signature check is on, [ADR-0002](adr/0002-agent-signature-trust.md),
[ADR-0006](adr/0006-unsigned-approvals.md)), and it is not expired: its `commit` equals the last commit
touching the phase's bound files, and no later rejection returned the video to this
phase or an earlier one ([phase contract](phase-contract.md#approvals-and-rollback)).
A phase's bound files are the deliverables `video.yaml` lists for it and the
fixed files its checks read, earlier phases' files included
(`channel_format.checks.bound_files`); the listing can add bound files but never
remove one. `video.yaml` itself is not bound, so advancing `phase` or `state` or
relisting `deliverables` expires nothing; a phase with no bound file has no
approval in force (ADR-0005).
On a clone without `.git`, `verify` runs no Git command and lists no approval
in force (`approvals: []`); `check` then has no verdicts.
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
| `{{rework_reason}}` | the `reason` of the current rejection (rework prompt); `channel_format.verify.rework_reason(verdict)`, `None` when there is none to give |
| `{{agent_rules}}` | the agent rules above |
| `{{owner_drafts}}` | storyboard prompt: the owner's pending drafts (ID, scene, sketch path), as data |
| `{{open_comments}}` | storyboard prompt: the open panel comments, as data |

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
