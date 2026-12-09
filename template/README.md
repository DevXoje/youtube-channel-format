# Channel repo

This repo is one YouTube channel in the
[channel format v1](https://github.com/DevXoje/youtube-channel-format/blob/main/docs/spec-v1.md).
Agents write it; the client you use to approve phases writes only
`videos/<video-id>/approvals.yaml`.

## Start

1. Edit `channel.yaml`: set `prefix` (lowercase letters and digits, at most 8),
   `id` and `name`, add your `brand` asset IDs and tune the `thresholds`. A check
   whose threshold is missing fails; there are no defaults.
2. Add your approver public keys to `.channel-format/allowed_signers` (see the spec).
3. Each video goes in its own folder `videos/<video-id>/` with a `video.yaml`.

## Prompts

`prompts/<phase>.md` is the prompt your client gives a generic agent for phases
1 `topic_selection`, 2 `research`, 4 `script_review` and 12 `publication`;
`prompts/rework.md` is used when you reject a gated phase. Edit them freely; keep
the `{{placeholders}}` the spec documents, since the client fills them and reports
any it does not know.
