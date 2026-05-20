# Spec 24: AST-Based Analysis - Tasks

## Phase 1: Infrastructure

- [ ] Add `tree-sitter` and grammar packages to pyproject.toml (optional extras group)
- [ ] Create `utils/ast_utils.py` with Tree-sitter parser initialization and import extraction
- [ ] Create `rules/` directory with initial Python anti-pattern Semgrep rules
- [ ] Write tests: parser initialization, import extraction from sample Python files

## Phase 2: Test Classification

- [ ] Implement `_classify_test_by_ast(file_path)` in `ast_analyzer.py`
- [ ] Define SIZE_INDICATORS and LEVEL_INDICATORS constants
- [ ] Implement fallback to regex when grammar unavailable
- [ ] Register `classify_test_by_ast` tool
- [ ] Write tests: classify unit/integration/e2e samples, fallback behavior

## Phase 3: Test-to-Code Mapping

- [ ] Implement `_build_ast_test_map()` using import resolution
- [ ] Integrate with existing `build_static_test_map` (AST map supplements naming map)
- [ ] Register `build_ast_test_map` tool
- [ ] Write tests: mapping accuracy vs naming-only, non-standard layouts

## Phase 4: Anti-Pattern Detection

- [ ] Create Semgrep rule files for Python, JS/TS, Java
- [ ] Implement `_detect_test_anti_patterns(file_path)` (invokes semgrep subprocess)
- [ ] Implement `_analyze_test_isolation(file_path)` (import vs mock analysis)
- [ ] Register both tools
- [ ] Write tests: anti-pattern detection on sample files, isolation analysis

## Phase 5: Integration

- [ ] Update `run_inventory_scan` to optionally use AST classification
- [ ] Add tools to SERVER_INSTRUCTIONS
- [ ] Update step_orchestrator Phase 3 guidance to mention AST tools
- [ ] Run full test suite
- [ ] Update CHANGELOG
