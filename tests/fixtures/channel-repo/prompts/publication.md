# Publication

Publish the approved video on YouTube and write `publication.yaml` with its video ID (11 characters of letters, digits, `_` and `-`) and the publication time in ISO 8601:

```yaml
youtube_id: "<video-id>"
published_at: "<YYYY-MM-DDTHH:MM:SSZ>"
```

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
