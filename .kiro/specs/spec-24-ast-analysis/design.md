# Spec 24: AST-Based Analysis - Design

## Architecture

New module: `lacuna_mcp_server/tools/ast_analyzer.py`

Utility layer: `lacuna_mcp_server/utils/ast_utils.py` (Tree-sitter wrappers)

Semgrep rules: `lacuna_mcp_server/rules/` directory with YAML rule files.

```
lacuna_mcp_server/
  tools/
    ast_analyzer.py          # MCP tools for AST-based analysis
  utils/
    ast_utils.py             # Tree-sitter parsing, import extraction
  rules/
    python_anti_patterns.yml # Semgrep rules for Python test anti-patterns
    js_anti_patterns.yml     # Semgrep rules for JS/TS test anti-patterns
    java_anti_patterns.yml   # Semgrep rules for Java test anti-patterns
```

## Classification Logic

### Test Size Classification (by imports/calls)

```python
SIZE_INDICATORS = {
    "large": ["requests.get", "urllib", "httpx", "subprocess", "socket"],
    "medium": ["sqlite3", "psycopg", "pymongo", "redis", "testcontainers", "docker"],
    "small": []  # default if no medium/large indicators found
}
```

Parse the test file's AST, extract all import statements and function calls. If any match `large` indicators, classify as Large. If any match `medium`, classify as Medium. Otherwise Small.

### Test Level Classification (by patterns)

- Unit: no external imports, mocks all dependencies, single-module focus
- Integration: imports multiple internal modules or uses real local services
- E2E: uses browser automation (playwright, selenium), HTTP client to running server

### Test-to-Code Mapping (by imports)

Parse test file imports. For each `from src.module import X`, map the test to `src/module.py`. This is more accurate than naming conventions for projects with non-standard layouts.

## Anti-Pattern Detection (Semgrep Rules)

Example Python rule:

```yaml
rules:
  - id: hardcoded-sleep
    pattern: time.sleep($X)
    message: "Hardcoded sleep in test - use polling/wait_for instead"
    severity: WARNING
    metadata:
      gap_type: brittle
      pattern_type: timing_assumption
```

Rules detect:
- `time.sleep()` / `asyncio.sleep()` with literal values
- Shared mutable module-level state
- Real HTTP calls without mocking
- Missing assertions (test functions with no assert)
- Retry loops with fixed counts

## Tools

### `classify_test_by_ast`

Input: file path. Output: `{level, size, indicators: [reasons]}`.

### `build_ast_test_map`

Input: none (uses inventory). Output: enriched test-to-source map with confidence scores.

### `detect_test_anti_patterns`

Input: file path or "all". Output: list of `{file, line, pattern_type, message, severity}`.

### `analyze_test_isolation`

Input: file path. Output: `{direct_calls: [...], mocked: [...], unmocked_externals: [...]}`.

## Dependencies

- `tree-sitter` >= 0.22 (core parser) — **optional extras group** `[ast]`
- `tree-sitter-python`, `tree-sitter-javascript`, `tree-sitter-java` (grammars) — in same extras group
- Semgrep: invoked as subprocess (`semgrep --config rules/ --json`), not a Python library dependency
- The server installs and runs without these. Tools return "AST analysis requires the `ast` extras. Install with: `pip install lacuna-mcp-server[ast]`" when unavailable.

## Subprocess Observability

Every subprocess invocation (semgrep) must log at DEBUG level:
- Command and arguments
- Working directory
- Exit code
- Duration in milliseconds
- First 500 chars of stderr (if non-empty)

## Fallback Strategy

If Tree-sitter grammar is unavailable:
1. Log warning
2. Fall back to regex-based import extraction
3. Mark classification confidence as "low"
