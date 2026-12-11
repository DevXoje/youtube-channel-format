# Script review

Review the script and write `review.md` with a `## Findings` section: one finding per line as `- [blocking] <text>`, `- [major] <text>` or `- [minor] <text>`. Only `[blocking]` findings stop the phase. This phase waits for the owner's approval.

## Context

- Channel: {{channel}}
- Video: {{video}}
- Phase: {{phase}}
- Expected deliverables: {{deliverables}}
- Thresholds from `channel.yaml`: {{thresholds}}
- Checks failing on the last run: {{failing_checks}}

## Rules

{{agent_rules}}
