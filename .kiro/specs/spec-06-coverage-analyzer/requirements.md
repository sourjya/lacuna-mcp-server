# spec-06-coverage-analyzer: Requirements

## User Stories

1. **US-01**: As a developer, I can ingest a Cobertura XML coverage report so that the server has per-file line and branch coverage data.
   - AC: `ingest_coverage_report` parses Cobertura XML format
   - AC: Extracts per-file line coverage rate and branch coverage rate
   - AC: Handles files up to 50MB without crashing

2. **US-02**: As a developer, I can ingest an LCOV coverage report so that the server supports the most common coverage formats.
   - AC: `ingest_coverage_report` parses LCOV format
   - AC: Extracts per-file line hit/miss counts
   - AC: Auto-detects format from file content

3. **US-03**: As a developer, I can build a static test-to-code mapping so that I know which tests cover which source files.
   - AC: `build_static_test_map` maps test files to source files via naming conventions
   - AC: Maps `test_foo.py` to `foo.py`, `test_bar.test.ts` to `bar.ts`
   - AC: Reports unmapped source files

4. **US-04**: As a developer, I can get a coverage summary and list uncovered/weakly-covered files.
   - AC: `get_coverage_summary` returns per-file coverage stats
   - AC: `list_uncovered_files` returns files below a threshold
   - AC: `list_weakly_covered_files` returns files with high line but low branch coverage

5. **US-05**: As a developer, I can clear coverage data to re-ingest.
   - AC: `clear_coverage_data` resets all coverage state

## Non-Functional Requirements

- NFR-01: Coverage parsing handles files up to 50MB
- NFR-02: No external dependencies for XML parsing (use stdlib xml.etree)
- NFR-03: Format auto-detection from file content (not extension)

## Out of Scope

- JaCoCo XML parsing (defer to later spec)
- Per-test coverage (requires special tooling)
- Dynamic coverage analysis beyond report ingestion
