# Spec 23: Per-Test Dynamic Coverage Context

## Overview

Add support for per-test coverage attribution - knowing which specific test exercised which lines. This uses coverage.py's `--cov-context=test_function` feature (and equivalents in other ecosystems) to answer: "which tests cover this code?" rather than just "is this code covered?"

## User Stories

1. **As an auditor**, I want to ingest per-test coverage data, so that I can identify which specific tests exercise which source lines.
   - AC: `ingest_per_test_coverage` parses a coverage.py JSON report with dynamic contexts and stores per-test line attribution.

2. **As an auditor**, I want to query which tests cover a specific file or function, so that I can assess whether coverage is meaningful or incidental.
   - AC: `get_tests_covering_file(path)` returns a list of test functions that executed lines in that file.

3. **As an auditor**, I want to identify "incidental coverage" - lines covered only as side effects of unrelated tests, so that I can flag them as effectively untested.
   - AC: `list_incidentally_covered_files` returns files where coverage comes only from tests that don't target them (no naming match, no direct import).

4. **As an auditor**, I want guidance on how to generate per-test coverage data for the target project, so that I can instruct the user.
   - AC: `get_per_test_coverage_instructions` returns language-specific commands (pytest-cov, Jest, etc.).

## Non-Functional Requirements

- Parsing a 50MB coverage JSON with contexts completes in < 10 seconds.
- Per-test data is optional - the audit works without it but produces richer findings when available.
- Storage is in-memory, same pattern as existing coverage data.

## Out of Scope

- Running pytest or any test command on behalf of the user.
- Supporting per-test coverage for languages without tooling (Rust, Go - no standard per-test context).
- Mutation testing integration with per-test data (future spec).
