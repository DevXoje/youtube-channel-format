# Marketing

Write `marketing.yaml` with `title`, `description`, `tags` (a list) and `thumbnail` (path of a PNG, default `thumbnail.png`), within `max_title_chars`, `max_description_chars` and `max_tags`. The thumbnail is 16:9 and at least the `thumbnail` size:

```yaml
title: <title>
description: <description>
tags: [<tag>, <tag>]
thumbnail: thumbnail.png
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
