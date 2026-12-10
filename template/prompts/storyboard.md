# Storyboard

Write `storyboard.md` with at least one scene per block of `script.md`, in the order of the script blocks. Each scene is a `## <scene-id> (<script block>)` heading followed by a line naming its assets by library ID:

```markdown
## s1 (<script block>)
assets: <asset-id>, <asset-id>
```

Every asset must exist in the channel asset library. This phase waits for the owner's approval.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
