# Research

Research the approved topic and write `research.md` with two sections. `## Sources` lists one source per line as `- [S<n>] <reference>` (a URL or a bibliographic citation), at least `min_sources` distinct ids. `## Claims` lists one claim per line as `- claim: <text> [S<n>]`, each citing at least one of those source ids:

```markdown
## Sources
- [S1] <URL or citation>
## Claims
- claim: <text> [S1]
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
