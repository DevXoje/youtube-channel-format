# Animation

Render each storyboard scene to `renders/<scene-id>.mp4`, kept in sync with its narration within `max_sync_offset_ms`. When media checks are manual, this phase waits for the owner's approval and verdict.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
