# Topic selection

Propose the topic of the video and write `topic.md`. It starts with a frontmatter holding the non-empty fields `topic`, `angle` and `audience`; the body is free notes:

```markdown
---
topic: <topic>
angle: <angle>
audience: <audience>
---
<notes>
```

Do not repeat the topic and angle of another video of the channel (compared ignoring case and extra spaces); the same topic with a different angle is fine. This phase waits for the owner's approval.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
