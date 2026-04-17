# spec-09-scoring-engine: Requirements

## User Stories

1. **US-01**: As a developer, I can score all findings using a weighted priority formula so that I know which gaps to fix first.
   - AC: `score_all_findings` applies formula: 0.30*risk + 0.20*usage + 0.15*complexity + 0.15*testability + 0.20*roi
   - AC: Updates priority_score on each Finding
   - AC: Returns sorted results

2. **US-02**: As a developer, I can view and adjust scoring weights so that I can tune priorities for my project.
   - AC: `get_scoring_weights` returns current weights
   - AC: `set_scoring_weights` accepts custom weights that sum to 1.0

## Out of Scope

- Modifiers (diff-based, flaky, CI artifact) - defer to later
- Remediation planning (spec-15)
