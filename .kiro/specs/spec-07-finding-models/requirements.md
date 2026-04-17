# spec-07-finding-models: Requirements

## User Stories

1. **US-01**: As a developer, I can represent testing gaps as structured findings with evidence, R-QPS tags, and confidence levels so that gaps are machine-readable and actionable.
   - AC: Finding model has id, category, title, summary, evidence, gap_type, rqps, confidence
   - AC: All enum fields validated by Pydantic
   - AC: Evidence model captures files, tests, line numbers, commands, artifacts

## Non-Functional Requirements

- NFR-01: Finding IDs are stable (TG-001, TG-002, ...) for cross-run diffing
- NFR-02: All fields have Pydantic Field descriptions

## Out of Scope

- CRUD tools for findings (spec-08)
- Scoring logic (spec-09)
