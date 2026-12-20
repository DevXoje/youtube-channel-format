# Script

Write `script.json` for the researched topic: an object with `beats`, a list in video order. Each beat is `{"id": "b<n>", "block": "<block>", "text": "<what the voice says>", "hold_s": <seconds of pause, >= 0>}`; IDs are unique and unknown keys are rejected. Include every block of `structure` in that order (extra blocks are allowed). The estimated duration, each beat's words ÷ `words_per_minute` × 60 plus its `hold_s`, must stay between `min_duration_s` and `max_duration_s`.

```json
{"beats": [{"id": "b1", "block": "hook", "text": "<text>", "hold_s": 0.5}]}
```

Then generate `script.md` from it with `channel-format script-md videos/<video-id>` and commit both. Never edit `script.md` by hand: the check fails when it differs from the command's output, so change `script.json` and run the command again.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
