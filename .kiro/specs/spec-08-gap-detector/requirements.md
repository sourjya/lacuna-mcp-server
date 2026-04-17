# spec-08-gap-detector: Requirements

## User Stories

1. **US-01**: As a developer, I can run gap detection to automatically identify testing gaps from inventory and coverage data.
   - AC: `detect_gaps` analyzes unmapped source files, low-coverage files, and missing test levels
   - AC: Creates Finding objects with evidence, R-QPS tags, and confidence
   - AC: Generates stable TG-NNN IDs

2. **US-02**: As a developer, I can manually add, update, get, list, and delete findings for gaps the auto-detection missed.
   - AC: Full CRUD on findings
   - AC: List supports filtering by category, gap_type, confidence

3. **US-03**: As a developer, I can clear all findings to re-run detection.

## Out of Scope

- Scoring (spec-09)
- Deep checks (spec-10+)
