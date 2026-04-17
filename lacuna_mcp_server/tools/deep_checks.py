"""Deep check analyzers for Phase 6 of the audit workflow.

Provides targeted analysis tools that run expensive checks only where
ROI justifies it: mutation testing gaps, flakiness indicators, performance
regression gaps, fuzz/property test gaps, and data/environment isolation.

Each analyzer reads from inventory and coverage data, then creates
findings in _deep_check_findings. These are separate from the main
_findings in gap_detector to allow independent clearing.

See also: docs/architecture/master-spec.md section 6.6
"""

from __future__ import annotations

import re

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.models.finding_models import (
    Confidence,
    Evidence,
    Finding,
    FindingCategory,
    GapType,
    RQPSTags,
)

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

_deep_check_findings: dict[str, Finding] = {}
_next_dc_id: int = 1

# Filename patterns suggesting high-value mutation/fuzz/perf targets
_HIGH_VALUE_PATTERNS = re.compile(
    r"(auth|payment|billing|crypto|security|login|token|session|password|secret|key|cert)",
    re.IGNORECASE,
)
_PARSER_PATTERNS = re.compile(
    r"(pars|serial|deserial|decode|encode|format|convert|transform|input|validat|sanitiz)",
    re.IGNORECASE,
)
_PERF_PATTERNS = re.compile(
    r"(handler|endpoint|route|api|worker|queue|batch|process|pipeline|stream)",
    re.IGNORECASE,
)


def _gen_dc_id() -> str:
    """Generate next deep check finding ID (DC-001, DC-002, ...)."""
    global _next_dc_id
    fid = f"DC-{_next_dc_id:03d}"
    _next_dc_id += 1
    return fid


def _add_dc_finding(
    category: str,
    title: str,
    summary: str,
    gap_type: str,
    risk: int = 2,
    confidence: str = "medium",
    evidence_files: list[str] | None = None,
    recommended_action: str = "",
) -> None:
    """Add a deep check finding to the module state."""
    fid = _gen_dc_id()
    _deep_check_findings[fid] = Finding(
        id=fid,
        category=FindingCategory(category),
        title=title,
        summary=summary,
        gap_type=GapType(gap_type),
        risk=risk,
        confidence=Confidence(confidence),
        evidence=Evidence(files=evidence_files or []),
        rqps=RQPSTags(risk=risk),
        recommended_action=recommended_action,
    )


# ──────────────────────────────────────────────
# Analyzers
# ──────────────────────────────────────────────


def _analyze_mutation_gaps() -> str:
    """Identify code that would benefit from mutation testing.

    Flags files with decent line coverage but high business risk,
    where mutation testing would reveal shallow assertions.

    Returns:
        Markdown summary of mutation gap findings.
    """
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages

    count = 0
    for fc in _file_coverages.values():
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
            )
            count += 1

    return f"# Mutation Gap Analysis\n\nIdentified {count} mutation testing candidate(s)."


def _analyze_flakiness() -> str:
    """Detect flaky test indicators from test inventory.

    Flags tests with names suggesting retry logic, timing sensitivity,
    or shared state patterns.

    Returns:
        Markdown summary of flakiness findings.
    """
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
            )
            count += 1

    return f"# Flakiness Analysis\n\nIdentified {count} potentially flaky test(s)."


def _analyze_performance_gaps() -> str:
    """Identify performance-sensitive code without benchmarks.

    Flags source files matching performance-related patterns that
    lack corresponding benchmark/performance tests.

    Returns:
        Markdown summary of performance gap findings.
    """
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    perf_tests = {te.file_path for te in _test_entries.values() if te.level.value == "performance"}
    count = 0
    for se in _source_entries.values():
        if _PERF_PATTERNS.search(se.file_path):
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
                )
                count += 1

    return f"# Performance Gap Analysis\n\nIdentified {count} file(s) missing benchmarks."


def _analyze_fuzz_property_gaps() -> str:
    """Identify parser/input code without fuzz or property tests.

    Flags source files with parsing/serialization patterns that
    lack corresponding fuzz or property-based tests.

    Returns:
        Markdown summary of fuzz/property gap findings.
    """
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    fuzz_tests = {te.file_path for te in _test_entries.values() if te.level.value in ("fuzz", "property")}
    count = 0
    for se in _source_entries.values():
        if _PARSER_PATTERNS.search(se.file_path):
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
                )
                count += 1

    return f"# Fuzz/Property Gap Analysis\n\nIdentified {count} file(s) missing fuzz/property tests."


def _analyze_data_env_isolation() -> str:
    """Check test data setup, teardown, and fixture isolation.

    Flags large/e2e tests that may have data or environment isolation
    issues based on their size classification.

    Returns:
        Markdown summary of data/env isolation findings.
    """
    from lacuna_mcp_server.tools.test_inventory import _test_entries

    count = 0
    for te in _test_entries.values():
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
            )
            count += 1

    return f"# Data/Environment Isolation Analysis\n\nFlagged {count} test(s) for isolation review."


def _clear_deep_checks() -> str:
    """Reset all deep check findings."""
    global _next_dc_id
    _deep_check_findings.clear()
    _next_dc_id = 1
    return "Deep check findings cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register deep check tools with the MCP server."""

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
