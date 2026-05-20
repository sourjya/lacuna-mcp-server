# Spec 24: AST-Based Analysis (Tree-sitter/Semgrep)

## Overview

Integrate Tree-sitter for cross-language AST parsing and Semgrep for syntax-aware pattern matching. This replaces the current naming-convention-only approach to test classification and test-to-code mapping with structural analysis of imports, fixtures, call patterns, and anti-patterns.

## User Stories

1. **As an auditor**, I want tests classified by their actual behavior (imports, fixtures, I/O calls) rather than folder name, so that a test using a real database is correctly classified as Medium even if it lives in `tests/unit/`.
   - AC: `classify_test_by_ast(file_path)` returns TestLevel and TestSize based on import analysis and call patterns.

2. **As an auditor**, I want test-to-code mapping based on import analysis and call graphs, so that mapping accuracy improves beyond naming conventions.
   - AC: `build_ast_test_map` produces a test-to-source map using import resolution and symbol references.

3. **As an auditor**, I want detection of anti-patterns in test code (hardcoded sleeps, real network calls, shared mutable state), so that Brittle findings have structural evidence.
   - AC: `detect_test_anti_patterns(file_path)` returns a list of anti-patterns with line numbers and pattern type.

4. **As an auditor**, I want mock/fixture usage analysis, so that I can identify tests that should use doubles but don't.
   - AC: `analyze_test_isolation(file_path)` reports which external dependencies are called directly vs mocked.

## Non-Functional Requirements

- Tree-sitter parsing must handle files up to 10MB without timeout.
- Semgrep rules are bundled as YAML in the package (no external registry dependency).
- Languages supported at launch: Python, JavaScript/TypeScript, Java.
- Graceful degradation: if tree-sitter grammar is unavailable for a language, fall back to regex/naming heuristics.
- New dependencies: `tree-sitter` (core), language grammars as optional extras.

## Out of Scope

- Full call-graph resolution across the entire codebase (too expensive for MCP tool response times).
- Custom user-defined Semgrep rules (future spec).
- Rewriting or auto-fixing anti-patterns (that's apply mode territory).
