# spec-06-coverage-analyzer: Tasks

## Phase 1: Data + Parsers (TDD)

- [ ] 1.1 RED+GREEN: FileCoverage dataclass, module state, clear
- [ ] 1.2 RED+GREEN: Cobertura XML parser
- [ ] 1.3 RED+GREEN: LCOV parser
- [ ] 1.4 RED+GREEN: Format auto-detection + ingest_coverage_report

## Phase 2: Mapping + Query Tools (TDD)

- [ ] 2.1 RED+GREEN: build_static_test_map
- [ ] 2.2 RED+GREEN: get_coverage_summary, list_uncovered_files, list_weakly_covered_files

## Phase 3: Integration

- [ ] 3.1 Wire into server.py, update state_collector, update instructions
- [ ] 3.2 All tests pass, lint, changelog, commit and merge
