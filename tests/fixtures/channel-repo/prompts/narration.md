# Narration

Record the narration: one audio file per storyboard scene, `narration/<scene-id>.wav` or `narration/<scene-id>.mp3`, total duration inside the thresholds and no silence (below `silence_threshold_db`) longer than `max_silence_s`.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
