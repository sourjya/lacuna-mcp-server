"""Deep check analyzers for Phase 6 of the audit workflow.

Architecture role: This module sits downstream of test_inventory (Phase 2) and
coverage_analyzer (Phases 3-4). It runs expensive, targeted analyses that are
only worthwhile on high-value code - mutation testing candidates, flakiness
indicators, performance gaps, fuzz/property gaps, and data/environment isolation
issues. Findings produced here feed into tools/ranking.py (Phase 8) and
remediation_planner alongside the main gap_detector findings.

Key design decisions:
- Deep check findings are stored in a separate dict (_deep_check_findings) from
  the main _findings in gap_detector.py. This separation allows independent
  clearing and avoids ID collisions (DC-xxx vs TG-xxx prefixes). Both finding
  sets use the same Finding model from models/finding_models.py.
- Each analyzer uses deferred imports (inside the function body) to read from
  coverage_analyzer and test_inventory module state. This avoids circular imports
  and ensures the data is read at call time, not at module load time.
- Detection is heuristic-based (regex on filenames/test names), not AST-based.
  This keeps analysis fast but means confidence is typically "low" or "medium".
  The LLM agent is expected to triage and confirm findings.

Internal flow:
1. The LLM calls individual analyze_* tools (not a single "run all" tool) so it
   can decide which checks are worth running based on the project context.
2. Each analyzer reads cross-module state, applies regex heuristics, and calls
   _add_dc_finding() to create Finding objects in _deep_check_findings.
3. Findings accumulate across multiple analyzer runs until explicitly cleared.

See also: docs/architecture/master-spec.md section 6.6
See also: models/finding_models.py for the Finding, GapType, Confidence enums
See also: tools/gap_detector.py for the main (non-deep) gap detection
"""

from __future__ import annotations

import re

from lacuna_mcp_server.utils.finding_store import FindingStore
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# FindingStore encapsulates the dict + ID generator. The alias below ensures
# existing imports of _deep_check_findings (tests, state_collector) still work.
_store = FindingStore("DC")
_deep_check_findings = _store.findings

# Regex patterns for identifying high-value files that warrant deeper analysis.
# These match against file paths (not contents) for speed.

# Security/financial code - highest mutation testing ROI because shallow
# assertions here have the worst business consequences.
_HIGH_VALUE_PATTERNS = re.compile(
    r"(auth|payment|billing|crypto|security|login|token|session|password|secret|key|cert)",
    re.IGNORECASE,
)

# Parser/serialization code - prime candidates for fuzz and property-based
# testing because they handle untrusted input with complex format rules.
_PARSER_PATTERNS = re.compile(
    r"(pars|serial|deserial|decode|encode|format|convert|transform|input|validat|sanitiz)",
    re.IGNORECASE,
)

# Performance-sensitive code - handlers, workers, pipelines that need
# benchmark tests to catch regressions before they reach production.
_PERF_PATTERNS = re.compile(
    r"(handler|endpoint|route|api|worker|queue|batch|process|pipeline|stream)",
    re.IGNORECASE,
)


def _add_dc_finding(
    category: str,
    title: str,
    summary: str,
    gap_type: str,
    risk: int = 2,
    confidence: str = "medium",
    evidence_files: list[str] | None = None,
    recommended_action: str = "",
    rule_id: str = "lacuna-deep-check",
    why: str = "",
    fix: str = "",
    symbol: str = "",
    blocking: bool = False,
) -> None:
    """Create a Finding and store it in _deep_check_findings.

    This is the single entry point for all deep check analyzers to record
    their results. It exists as a shared helper to enforce consistent Finding
    construction (evidence, R-QPS tags, enum conversion) across all analyzers.

    Args:
        category: FindingCategory value string (e.g. "unit", "fuzzing").
        title: Short human-readable title for the finding.
        summary: Detailed description of the gap and why it matters.
        gap_type: GapType value string (e.g. "weak", "missing", "brittle").
        risk: Risk score 1-5, defaults to 2 (moderate) for deep checks.
        confidence: Confidence level string ("low", "medium", "high").
        evidence_files: File paths that support this finding.
        recommended_action: Suggested remediation step for the LLM/user.
        rule_id: Stable rule identifier used for the fingerprint and hints.
        why: One-line reason this finding matters.
        fix: Concrete fix; every deep-check rule supplies one.
        symbol: Symbol or test name for test-level rules.
        blocking: True only for deterministic high-confidence rules.

    Side effects:
        Adds a new Finding to _deep_check_findings and increments the ID counter.
    """
    _store.add(
        category=category,
        title=title,
        summary=summary,
        gap_type=gap_type,
        risk=risk,
        confidence=confidence,
        recommended_action=recommended_action,
        evidence_files=evidence_files,
        rule_id=rule_id,
        why=why,
        fix=fix,
        symbol=symbol,
        blocking=blocking,
    )


# ──────────────────────────────────────────────
# Analyzers
# ──────────────────────────────────────────────


def _analyze_mutation_gaps() -> str:
    """Identify code that would benefit from mutation testing.

    Flags files with decent line coverage (>=60%) but high business risk
    (matching _HIGH_VALUE_PATTERNS). These are the worst "false sense of
    security" cases - coverage looks fine but assertions may be shallow,
    and mutation testing would reveal it.

    Justification: Line coverage alone doesn't prove test quality. A file
    with 80% coverage but no assertion on the return value is effectively
    untested. Mutation testing catches this, but is expensive to run
    everywhere - so we target it at high-value code.

    Returns:
        Markdown summary of mutation gap findings.

    Side effects:
        Reads from coverage_analyzer._file_coverages (cross-module state).
        Adds findings to _deep_check_findings.
    """
    # Deferred import to avoid circular dependency and read state at call time.
    # See also: tools/coverage_analyzer.py for _file_coverages population.
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages

    count = 0
    for fc in _file_coverages.values():
        # Only flag files that already have reasonable coverage - mutation testing
        # on uncovered code is pointless (write tests first, then mutate).
        if fc.line_rate >= 0.6 and _HIGH_VALUE_PATTERNS.search(fc.file_path):
            _add_dc_finding(
                category="unit",
                title=f"Mutation testing candidate: {fc.file_path}",
                summary=f"High-value file with {fc.line_rate:.0%} line coverage but no mutation testing.",
                gap_type="weak",
                risk=4,
                confidence="medium",
                evidence_files=[fc.file_path],
                recommended_action="Run mutation testing (mutmut/Stryker) on this file",
                rule_id="lacuna-mutation-candidate",
                why=(
                    f"{fc.file_path} is business-critical at {fc.line_rate:.0%} line coverage; "
                    "line coverage does not prove the assertions catch defects."
                ),
                fix=f"Run mutmut or Stryker on {fc.file_path} and strengthen assertions that let mutants survive.",
            )
            count += 1

    return f"# Mutation Gap Analysis\n\nIdentified {count} mutation testing candidate(s)."


def _analyze_flakiness() -> str:
    """Detect flaky test indicators from test inventory.

    Flags tests whose names or paths contain keywords suggesting retry logic,
    timing sensitivity, or shared state patterns (e.g. "retry", "sleep",
    "eventual"). These are heuristic signals - the test may be intentionally
    named this way, so confidence is "low".

    Justification: Flaky tests erode CI trust and waste developer time. Early
    detection via naming heuristics is cheap and catches the most obvious cases
    before they cause pipeline failures.

    Returns:
        Markdown summary of flakiness findings.

    Side effects:
        Reads from test_inventory._test_entries (cross-module state).
        Adds findings to _deep_check_findings.
    """
    # Deferred import - reads test_inventory state populated in Phase 2.
    from lacuna_mcp_server.tools.test_inventory import _test_entries

    flaky_patterns = re.compile(r"(retry|flaky|intermittent|timeout|sleep|wait|poll|eventual)", re.IGNORECASE)
    count = 0
    for te in _test_entries.values():
        if flaky_patterns.search(te.test_name) or flaky_patterns.search(te.file_path):
            _add_dc_finding(
                category="flakiness",
                title=f"Potential flaky test: {te.test_name}",
                summary=f"Test name/path suggests flakiness: {te.file_path}",
                gap_type="brittle",
                risk=3,
                confidence="low",
                evidence_files=[te.file_path],
                recommended_action="Investigate for timing sensitivity, shared state, or retry logic",
                rule_id="lacuna-flaky-test",
                why=f"{te.test_name} looks timing- or state-dependent and may pass or fail across runs.",
                fix="Replace fixed sleeps with polling and isolate shared state in function-scoped fixtures.",
                symbol=te.test_name,
            )
            count += 1

    return f"# Flakiness Analysis\n\nIdentified {count} potentially flaky test(s)."


def _analyze_performance_gaps() -> str:
    """Identify performance-sensitive code without benchmarks.

    Flags source files matching _PERF_PATTERNS (handlers, workers, pipelines)
    that lack corresponding benchmark/performance tests in the inventory.
    The match is filename-based: it checks whether the source file's base name
    appears in any performance-level test path.

    Justification: Performance regressions in handler/pipeline code are
    invisible without benchmarks. Identifying the gap early lets teams add
    benchmarks before regressions ship.

    Returns:
        Markdown summary of performance gap findings.

    Side effects:
        Reads from test_inventory._source_entries and _test_entries (cross-module).
        Adds findings to _deep_check_findings.
    """
    # Deferred imports - reads inventory state from Phase 2.
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    # Collect all file paths classified as performance-level tests.
    perf_tests = {te.file_path for te in _test_entries.values() if te.level.value == "performance"}
    count = 0
    for se in _source_entries.values():
        if _PERF_PATTERNS.search(se.file_path):
            # Heuristic: check if the source file's base name appears in any perf test path.
            # This is a loose match - it won't catch renamed test files.
            has_perf_test = any(se.file_path.split("/")[-1].replace(".py", "") in pt for pt in perf_tests)
            if not has_perf_test:
                _add_dc_finding(
                    category="performance",
                    title=f"No benchmark: {se.file_path}",
                    summary="Performance-sensitive file lacks benchmark tests.",
                    gap_type="missing",
                    risk=2,
                    confidence="low",
                    evidence_files=[se.file_path],
                    recommended_action="Add performance/benchmark tests",
                    rule_id="lacuna-no-benchmark",
                    why=f"{se.file_path} sits on a performance-sensitive path with no benchmark test.",
                    fix=f"Add a pytest-benchmark or timing-budget test for {se.file_path}.",
                )
                count += 1

    return f"# Performance Gap Analysis\n\nIdentified {count} file(s) missing benchmarks."


def _analyze_fuzz_property_gaps() -> str:
    """Identify parser/input code without fuzz or property tests.

    Flags source files matching _PARSER_PATTERNS (parsing, serialization,
    validation, input handling) that lack corresponding fuzz or property-based
    tests. Uses the same filename-based heuristic as _analyze_performance_gaps.

    Justification: Parser code handles untrusted input with complex format
    rules. Unit tests cover known cases; fuzz/property tests find the unknown
    edge cases that cause crashes or security vulnerabilities.

    Returns:
        Markdown summary of fuzz/property gap findings.

    Side effects:
        Reads from test_inventory._source_entries and _test_entries (cross-module).
        Adds findings to _deep_check_findings.
    """
    # Deferred imports - reads inventory state from Phase 2.
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    # Collect all file paths classified as fuzz or property-level tests.
    fuzz_tests = {te.file_path for te in _test_entries.values() if te.level.value in ("fuzz", "property")}
    count = 0
    for se in _source_entries.values():
        if _PARSER_PATTERNS.search(se.file_path):
            # Same loose filename match as performance gap detection.
            has_fuzz = any(se.file_path.split("/")[-1].replace(".py", "") in ft for ft in fuzz_tests)
            if not has_fuzz:
                _add_dc_finding(
                    category="fuzzing",
                    title=f"No fuzz/property test: {se.file_path}",
                    summary="Parser/input file lacks fuzz or property-based tests.",
                    gap_type="missing",
                    risk=3,
                    confidence="low",
                    evidence_files=[se.file_path],
                    recommended_action="Add Hypothesis/fuzz tests for input handling",
                    rule_id="lacuna-no-fuzz-test",
                    why=f"{se.file_path} parses untrusted input but has no fuzz or property-based test.",
                    fix=f"Add a Hypothesis test that feeds malformed input to {se.file_path}.",
                )
                count += 1

    return f"# Fuzz/Property Gap Analysis\n\nIdentified {count} file(s) missing fuzz/property tests."


def _analyze_data_env_isolation() -> str:
    """Check test data setup, teardown, and fixture isolation.

    Flags large-sized or E2E-level tests that may have data or environment
    isolation issues. These tests are the most likely to suffer from shared
    state, missing teardown, or environment coupling because they touch
    real databases, filesystems, or external services.

    Justification: Isolation failures in large/E2E tests cause the most
    painful debugging sessions - intermittent failures that depend on test
    execution order or leftover state from previous runs.

    Returns:
        Markdown summary of data/env isolation findings.

    Side effects:
        Reads from test_inventory._test_entries (cross-module state).
        Adds findings to _deep_check_findings.
    """
    # Deferred import - reads test_inventory state from Phase 2.
    from lacuna_mcp_server.tools.test_inventory import _test_entries

    count = 0
    for te in _test_entries.values():
        # Only flag large/E2E tests - small/medium tests are expected to be hermetic.
        if te.size.value == "large" or te.level.value == "e2e":
            _add_dc_finding(
                category="data_env",
                title=f"Isolation check needed: {te.test_name}",
                summary=f"Large/E2E test may have data or environment isolation issues: {te.file_path}",
                gap_type="brittle",
                risk=2,
                confidence="low",
                evidence_files=[te.file_path],
                recommended_action="Verify test data setup/teardown, check for shared state",
                rule_id="lacuna-isolation-check",
                why=f"{te.test_name} may share database or environment state with other tests.",
                fix="Use function-scoped fixtures and roll back or recreate state after each test.",
                symbol=te.test_name,
            )
            count += 1

    return f"# Data/Environment Isolation Analysis\n\nFlagged {count} test(s) for isolation review."


def _clear_deep_checks() -> str:
    """Reset all deep check findings and the ID counter.

    Called when the user wants to re-run deep checks from scratch. Does not
    affect gap_detector._findings - the two finding stores are independent.

    Returns:
        Confirmation string.

    Side effects:
        Clears _deep_check_findings dict and resets the ID generator.
    """
    _store.clear()
    return "Deep check findings cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────
# Mutation testing guidance
# ──────────────────────────────────────────────

# Language-to-tool mapping for mutation testing. Each entry provides
# the tool name, install command, and run command template. An optional
# `target_setup` names a config change needed before a targeted run.
_MUTATION_TOOLS: dict[str, dict[str, str]] = {
    "Python": {
        "tool": "mutmut",
        "install": "pip install mutmut",
        "run": "mutmut run",
        # mutmut 3 removed --paths-to-mutate; the target is a config key.
        # Verified against mutmut 3.10 configuration.py (LCN-12).
        "run_targeted": "mutmut run",
        "target_setup": "add `source_paths = {module}` to the `[mutmut]` section of `setup.cfg`",
        "report": "mutmut results",
        "docs": "https://mutmut.readthedocs.io/",
    },
    "JavaScript": {
        "tool": "Stryker",
        "install": "npx stryker init",
        "run": "npx stryker run",
        "run_targeted": "npx stryker run --mutate '{module}'",
        "report": "See stryker.log and reports/mutation/",
        "docs": "https://stryker-mutator.io/docs/stryker-js/introduction/",
    },
    "TypeScript": {
        "tool": "Stryker",
        "install": "npx stryker init",
        "run": "npx stryker run",
        "run_targeted": "npx stryker run --mutate '{module}'",
        "report": "See stryker.log and reports/mutation/",
        "docs": "https://stryker-mutator.io/docs/stryker-js/introduction/",
    },
    "Java": {
        "tool": "PIT (pitest)",
        "install": "Add pitest-maven plugin to pom.xml",
        "run": "mvn test-compile pitest:mutationCoverage",
        "run_targeted": "mvn pitest:mutationCoverage -DtargetClasses={module}",
        "report": "See target/pit-reports/",
        "docs": "https://pitest.org/quickstart/maven/",
    },
    "C#": {
        "tool": "Stryker.NET",
        "install": "dotnet tool install -g dotnet-stryker",
        "run": "dotnet stryker",
        "run_targeted": "dotnet stryker --mutate '{module}'",
        "report": "See StrykerOutput/",
        "docs": "https://stryker-mutator.io/docs/stryker-net/introduction/",
    },
    "PHP": {
        "tool": "Infection",
        "install": "composer require --dev infection/infection",
        "run": "vendor/bin/infection",
        "run_targeted": "vendor/bin/infection --filter={module}",
        "report": "See infection.log",
        "docs": "https://infection.github.io/guide/",
    },
}


def _get_mutation_testing_commands(target_module: str = "") -> str:
    """Generate language-specific mutation testing commands.

    Uses the detected project languages to provide install, run, and
    report commands for the appropriate mutation testing tool.

    Args:
        target_module: Optional specific module/file to target. If provided,
            generates a targeted command instead of full-project scan.

    Returns:
        Markdown with commands for each detected language.
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    if not _project_context.languages:
        return "No languages detected. Set project context first (set_project_context or detect_project_stack)."

    lines = ["# Mutation Testing Commands", ""]

    for lang in _project_context.languages:
        lang_name = lang.value  # e.g., "Python", "JavaScript"
        if lang_name not in _MUTATION_TOOLS:
            lines.append(f"## {lang_name}")
            lines.append(f"No mutation testing tool configured for {lang_name}.")
            lines.append("")
            continue

        tool = _MUTATION_TOOLS[lang_name]
        lines.append(f"## {lang_name} — {tool['tool']}")
        lines.append("")
        lines.append(f"**Install**: `{tool['install']}`")
        lines.append("")

        if target_module:
            # Some tools (mutmut 3) take the target from config, not the CLI.
            if "target_setup" in tool:
                lines.append(f"**Set target**: {tool['target_setup'].format(module=target_module)}")
                lines.append("")
            cmd = tool["run_targeted"].format(module=target_module)
            lines.append(f"**Run (targeted)**: `{cmd}`")
        else:
            lines.append(f"**Run (full)**: `{tool['run']}`")

        lines.append("")
        lines.append(f"**Report**: {tool['report']}")
        lines.append(f"**Docs**: {tool['docs']}")
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# Performance benchmark guidance
# ──────────────────────────────────────────────

_BENCHMARK_TOOLS: dict[str, dict[str, str]] = {
    "Python": {
        "tool": "pytest-benchmark",
        "install": "pip install pytest-benchmark",
        "run": "pytest --benchmark-only",
        "run_targeted": "pytest --benchmark-only -k {function}",
        "compare": "pytest --benchmark-compare",
        "docs": "https://pytest-benchmark.readthedocs.io/",
    },
    "JavaScript": {
        "tool": "vitest bench",
        "install": "npm install -D vitest",
        "run": "npx vitest bench",
        "run_targeted": "npx vitest bench --filter {function}",
        "compare": "Compare against saved baselines in bench/ directory",
        "docs": "https://vitest.dev/guide/features.html#benchmarking",
    },
    "TypeScript": {
        "tool": "vitest bench",
        "install": "npm install -D vitest",
        "run": "npx vitest bench",
        "run_targeted": "npx vitest bench --filter {function}",
        "compare": "Compare against saved baselines in bench/ directory",
        "docs": "https://vitest.dev/guide/features.html#benchmarking",
    },
    "Java": {
        "tool": "JMH (Java Microbenchmark Harness)",
        "install": "Add jmh-core and jmh-generator-annprocess to pom.xml",
        "run": "mvn clean install && java -jar target/benchmarks.jar",
        "run_targeted": "java -jar target/benchmarks.jar {function}",
        "compare": "Use JMH JSON output with jmh-visualizer",
        "docs": "https://openjdk.org/projects/code-tools/jmh/",
    },
    "Go": {
        "tool": "go test -bench",
        "install": "Built-in (no install needed)",
        "run": "go test -bench=. -benchmem ./...",
        "run_targeted": "go test -bench={function} -benchmem ./...",
        "compare": "Use benchstat for comparison: go install golang.org/x/perf/cmd/benchstat@latest",
        "docs": "https://pkg.go.dev/testing#hdr-Benchmarks",
    },
    "Rust": {
        "tool": "criterion",
        "install": "Add criterion = \"0.5\" to [dev-dependencies] in Cargo.toml",
        "run": "cargo bench",
        "run_targeted": "cargo bench -- {function}",
        "compare": "criterion auto-compares against previous runs",
        "docs": "https://bheisler.github.io/criterion.rs/book/",
    },
}


def _get_benchmark_commands(target_function: str = "") -> str:
    """Generate language-specific performance benchmark commands.

    Args:
        target_function: Optional function/method name to benchmark specifically.

    Returns:
        Markdown with benchmark setup commands for each detected language.
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    if not _project_context.languages:
        return "No languages detected. Set project context first."

    lines = ["# Performance Benchmark Commands", ""]

    for lang in _project_context.languages:
        lang_name = lang.value
        if lang_name not in _BENCHMARK_TOOLS:
            lines.append(f"## {lang_name}")
            lines.append(f"No benchmark tool configured for {lang_name}.")
            lines.append("")
            continue

        tool = _BENCHMARK_TOOLS[lang_name]
        lines.append(f"## {lang_name} — {tool['tool']}")
        lines.append("")
        lines.append(f"**Install**: `{tool['install']}`")
        lines.append("")

        if target_function:
            cmd = tool["run_targeted"].format(function=target_function)
            lines.append(f"**Run (targeted)**: `{cmd}`")
        else:
            lines.append(f"**Run**: `{tool['run']}`")

        lines.append(f"**Compare**: {tool['compare']}")
        lines.append(f"**Docs**: {tool['docs']}")
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# Fuzz/property testing guidance
# ──────────────────────────────────────────────

_FUZZ_TOOLS: dict[str, dict[str, str]] = {
    "Python": {
        "tool": "Hypothesis",
        "install": "pip install hypothesis",
        "example": "from hypothesis import given, strategies as st\n\n@given(st.text())\ndef test_parse(input_str):\n    # Property: parse should never crash\n    result = parse(input_str)\n    assert result is not None or result is None", # noqa: E501
        "docs": "https://hypothesis.readthedocs.io/",
    },
    "JavaScript": {
        "tool": "fast-check",
        "install": "npm install -D fast-check",
        "example": "import fc from 'fast-check';\n\ntest('parse never crashes', () => {\n  fc.assert(fc.property(fc.string(), (s) => {\n    expect(() => parse(s)).not.toThrow();\n  }));\n});", # noqa: E501
        "docs": "https://fast-check.dev/",
    },
    "TypeScript": {
        "tool": "fast-check",
        "install": "npm install -D fast-check",
        "example": "import fc from 'fast-check';\n\ntest('parse never crashes', () => {\n  fc.assert(fc.property(fc.string(), (s: string) => {\n    expect(() => parse(s)).not.toThrow();\n  }));\n});", # noqa: E501
        "docs": "https://fast-check.dev/",
    },
    "Java": {
        "tool": "jqwik",
        "install": "Add net.jqwik:jqwik to test dependencies",
        "example": "@Property\nvoid parseNeverCrashes(@ForAll String input) {\n    assertDoesNotThrow(() -> parse(input));\n}", # noqa: E501
        "docs": "https://jqwik.net/",
    },
    "Go": {
        "tool": "go test -fuzz (built-in)",
        "install": "Built-in (Go 1.18+, no install needed)",
        "example": "func FuzzParse(f *testing.F) {\n    f.Add(\"hello\")\n    f.Fuzz(func(t *testing.T, input string) {\n        Parse(input) // should not panic\n    })\n}", # noqa: E501
        "docs": "https://go.dev/doc/security/fuzz/",
    },
    "Rust": {
        "tool": "cargo-fuzz (libFuzzer)",
        "install": "cargo install cargo-fuzz",
        "example": "// In fuzz/fuzz_targets/parse.rs\nfuzz_target!(|data: &[u8]| {\n    if let Ok(s) = std::str::from_utf8(data) {\n        let _ = parse(s);\n    }\n});", # noqa: E501
        "docs": "https://rust-fuzz.github.io/book/cargo-fuzz.html",
    },
    "C++": {
        "tool": "libFuzzer",
        "install": "Compile with -fsanitize=fuzzer (Clang)",
        "example": "extern \"C\" int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {\n    std::string input(reinterpret_cast<const char*>(data), size);\n    parse(input);\n    return 0;\n}", # noqa: E501
        "docs": "https://llvm.org/docs/LibFuzzer.html",
    },
}


def _get_fuzz_testing_commands() -> str:
    """Generate language-specific fuzz/property testing guidance.

    Returns:
        Markdown with tool, install, example, and docs for each detected language.
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    if not _project_context.languages:
        return "No languages detected. Set project context first."

    lines = ["# Fuzz / Property Testing Commands", ""]

    for lang in _project_context.languages:
        lang_name = lang.value
        if lang_name not in _FUZZ_TOOLS:
            lines.append(f"## {lang_name}")
            lines.append(f"No fuzz/property testing tool configured for {lang_name}.")
            lines.append("")
            continue

        tool = _FUZZ_TOOLS[lang_name]
        lines.append(f"## {lang_name} — {tool['tool']}")
        lines.append("")
        lines.append(f"**Install**: `{tool['install']}`")
        lines.append("")
        lines.append("**Example**:")
        lines.append(f"```\n{tool['example']}\n```")
        lines.append("")
        lines.append(f"**Docs**: {tool['docs']}")
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# Flakiness fix guidance
# Based on Luo et al. (FSE 2014) root-cause taxonomy
# ──────────────────────────────────────────────

_FLAKINESS_FIXES: dict[str, dict[str, str]] = {
    "timing": {
        "cause": "Hardcoded sleeps or fixed timeouts",
        "fix": "Replace time.sleep() with polling/retry utilities that wait for a condition",
        "tools": "tenacity (Python), waitFor (Testing Library), Eventually (Go)",
        "example": "Use `tenacity.retry(wait=wait_fixed(0.1), stop=stop_after_delay(5))` or `await waitFor(() => expect(el).toBeVisible())`", # noqa: E501
    },
    "concurrency": {
        "cause": "Race conditions, atomicity violations, deadlocks",
        "fix": "Isolate shared resources per test, use locks or single-threaded test execution",
        "tools": "pytest-xdist with --forked, Jest --runInBand, synchronized test fixtures",
        "example": "Run flaky concurrent tests with `pytest -n0` (single process) to confirm the race, then add proper synchronization", # noqa: E501
    },
    "shared_state": {
        "cause": "Module-level mutable state, database pollution, file system leftovers",
        "fix": "Use function-scoped fixtures, tmp_path, database transactions with rollback",
        "tools": "pytest fixtures (scope=function), Jest beforeEach, Testcontainers",
        "example": "Wrap each test in a DB transaction: `@pytest.fixture(autouse=True) def db_session(db): with db.begin(): yield; db.rollback()`", # noqa: E501
    },
    "network": {
        "cause": "Real HTTP calls to external services that may be slow or unavailable",
        "fix": "Mock all external network calls; use recorded responses for integration tests",
        "tools": "responses/httpretty (Python), msw/nock (JS), WireMock (Java)",
        "example": "Use `@responses.activate` decorator and `responses.add(responses.GET, url, json={...})` to stub HTTP", # noqa: E501
    },
    "ordering": {
        "cause": "Tests depend on execution order or state from previous tests",
        "fix": "Make each test fully independent; reset all state in setup/teardown",
        "tools": "pytest-randomly (randomize order to detect), pytest --forked (isolate)",
        "example": "Run `pytest -p randomly` to randomize order. If tests fail, they have ordering dependencies to fix.", # noqa: E501
    },
}


def _get_flakiness_fix_guidance(category: str = "") -> str:
    """Get root-cause-specific remediation advice for flaky tests.

    Based on the Luo et al. (FSE 2014) taxonomy of flaky test root causes.

    Args:
        category: Specific flakiness category (timing, concurrency, shared_state,
            network, ordering). Empty string returns all categories.

    Returns:
        Markdown with cause, fix, tools, and example for the category.
    """
    if category and category not in _FLAKINESS_FIXES:
        valid = ", ".join(_FLAKINESS_FIXES.keys())
        return f"Category '{category}' not recognized. Valid categories: {valid}"

    categories = [category] if category else list(_FLAKINESS_FIXES.keys())

    lines = ["# Flakiness Fix Guidance", ""]

    for cat in categories:
        info = _FLAKINESS_FIXES[cat]
        lines.append(f"## {cat.replace('_', ' ').title()}")
        lines.append("")
        lines.append(f"**Root cause**: {info['cause']}")
        lines.append(f"**Fix**: {info['fix']}")
        lines.append(f"**Tools**: {info['tools']}")
        lines.append(f"**Example**: {info['example']}")
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register deep check tools with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules in
    tools/. Each tool is a thin async wrapper around the underscore-prefixed
    analyzer functions above. The tools are individually callable so the LLM
    agent can decide which checks to run based on project context.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 5 analyzer tools and no clear tool (clearing is done via
        the step_orchestrator's phase reset, not exposed as a standalone tool).
    """

    @mcp.tool()
    async def analyze_mutation_gaps(ctx: Context) -> str:
        """Identify high-value code that would benefit from mutation testing.

        Flags files with decent coverage but high business risk (auth, payments, etc.)
        where mutation testing would reveal shallow assertions.
        """
        return _analyze_mutation_gaps()

    @mcp.tool()
    async def analyze_flakiness(ctx: Context) -> str:
        """Detect flaky test indicators from test names and paths.

        Flags tests with names suggesting retry logic, timing sensitivity,
        or shared state patterns.
        """
        return _analyze_flakiness()

    @mcp.tool()
    async def analyze_performance_gaps(ctx: Context) -> str:
        """Identify performance-sensitive code without benchmark tests.

        Flags handler, API, worker, and pipeline code that lacks
        corresponding performance/benchmark tests.
        """
        return _analyze_performance_gaps()

    @mcp.tool()
    async def analyze_fuzz_property_gaps(ctx: Context) -> str:
        """Identify parser/input code without fuzz or property-based tests.

        Flags serialization, parsing, validation, and input handling code
        that lacks Hypothesis/fuzz test coverage.
        """
        return _analyze_fuzz_property_gaps()

    @mcp.tool()
    async def analyze_data_env_isolation(ctx: Context) -> str:
        """Check test data and environment isolation for large/E2E tests.

        Flags tests that may have shared state, missing teardown, or
        environment coupling issues.
        """
        return _analyze_data_env_isolation()

    @mcp.tool()
    async def get_mutation_testing_commands(
        ctx: Context, target_module: str = ""
    ) -> str:
        """Get language-specific mutation testing commands for this project.

        Returns install, run, and report commands for the appropriate
        mutation testing tool (mutmut, Stryker, PIT, Infection) based on
        detected languages. Optionally target a specific module/file.
        """
        return _get_mutation_testing_commands(target_module)

    @mcp.tool()
    async def get_benchmark_commands(
        ctx: Context, target_function: str = ""
    ) -> str:
        """Get language-specific performance benchmark commands.

        Returns install, run, and compare commands for the appropriate
        benchmark tool (pytest-benchmark, vitest bench, JMH, criterion)
        based on detected languages. Optionally target a specific function.
        """
        return _get_benchmark_commands(target_function)

    @mcp.tool()
    async def get_fuzz_testing_commands(ctx: Context) -> str:
        """Get language-specific fuzz/property testing guidance.

        Returns tool, install command, example code, and documentation
        links for Hypothesis (Python), fast-check (JS/TS), jqwik (Java),
        go test -fuzz (Go), cargo-fuzz (Rust), or libFuzzer (C++).
        """
        return _get_fuzz_testing_commands()

    @mcp.tool()
    async def get_flakiness_fix_guidance(ctx: Context, category: str = "") -> str:
        """Get root-cause-specific remediation advice for flaky tests.

        Categories: timing, concurrency, shared_state, network, ordering.
        Leave empty to get guidance for all categories.
        Based on Luo et al. (FSE 2014) flaky test root-cause taxonomy.
        """
        return _get_flakiness_fix_guidance(category)
