# Post-production

Add sound effects and music to the exported video and write it to `post/final.mp4`, with loudness within `lufs_tolerance` of `target_lufs`. List every music track in `music.yaml`, each with a non-empty license:

```yaml
tracks:
  - title: <title>
    source: <where it comes from>
    license: <license>
```

This phase waits for the owner's approval.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
