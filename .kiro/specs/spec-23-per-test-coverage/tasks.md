# Spec 23: Per-Test Dynamic Coverage Context - Tasks

## Phase 0: Format Validation

- [ ] Run `pytest --cov --cov-context=test_function --cov-report=json` on this project
- [ ] Capture actual JSON structure and document in design.md
- [ ] Adjust PerTestCoverage model to match real format

## Phase 1: Data Model

- [ ] Add `PerTestCoverage` model to `coverage_models.py`
- [ ] Add module-level state `_per_test_data` and `_file_to_tests` to `coverage_analyzer.py`
- [ ] Write tests: model creation, serialization

## Phase 2: Ingestion

- [ ] Implement `_ingest_per_test_coverage(report_path)` parser for coverage.py JSON with contexts
- [ ] Build reverse index (file -> tests) during ingestion
- [ ] Write tests: parse valid JSON, handle missing contexts key, handle empty data

## Phase 3: Query Tools

- [ ] Implement `get_tests_covering_file` tool
- [ ] Implement `list_incidentally_covered_files` tool (cross-reference with static map)
- [ ] Implement `get_per_test_coverage_instructions` tool (stack-aware)
- [ ] Register all tools, add to SERVER_INSTRUCTIONS
- [ ] Write tests: query with data, query with no data, incidental detection logic

## Phase 4: Gap Detection Integration

- [ ] Update `detect_gaps` to use per-test data when available (optional enhancement)
- [ ] Add "incidental coverage" as evidence for Weak gap type
- [ ] Write tests: gap detection with and without per-test data
- [ ] Update CHANGELOG
