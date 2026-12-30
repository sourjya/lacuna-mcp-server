"""Gap detector tools for Phase 5 of the audit workflow.

Architecture role: This module is the primary gap detection engine. It sits
between the data-gathering phases (inventory Phase 2, coverage Phases 3-4) and
the analysis phases (deep checks Phase 6, scoring Phase 8). It reads cross-module
state from coverage_analyzer and test_inventory, then produces Finding objects
that flow downstream into tools/ranking.py and remediation_planner.

Key design decisions:
- Findings use a TG-xxx ID prefix (Testing Gap) to distinguish them from
  deep_checks.py's DC-xxx findings. Both use the same Finding model from
  models/finding_models.py and both feed into tools/ranking.py.
- Auto-detection (_detect_gaps) runs three sub-detectors in sequence:
  unmapped sources, low coverage, and weak branch coverage. Each creates
  findings independently - there's no deduplication because the gap types
  are distinct (MISSING vs WEAK).
- CRUD operations (add/get/update/delete/list/clear) are exposed as MCP tools
  so the LLM agent can manually create findings for gaps that auto-detection
  missed, or remove false positives. This human-in-the-loop design is
  intentional - heuristic detection is imperfect.
- The update_finding tool accepts kwargs and uses setattr, which means it can
  update any Finding field. This is flexible but relies on the LLM providing
  valid field names - Pydantic validation catches invalid values at runtime.

Internal flow:
1. LLM calls detect_gaps after inventory and coverage data are populated.
2. _detect_gaps calls three sub-detectors that read cross-module state.
3. Sub-detectors call _add_finding to create Finding objects in _findings.
4. LLM reviews findings via list_findings/get_finding, adjusts via update/delete.
5. Findings are ranked by tools/ranking.py and exported by comprehensive_exporter.

See also: models/finding_models.py for the Finding model and enums
See also: tools/deep_checks.py for Phase 6 deep analysis findings
See also: tools/coverage_analyzer.py for _file_coverages and _source_to_test_map
See also: tools/test_inventory.py for _source_entries and _test_entries
"""

from __future__ import annotations

import ast
from pathlib import Path

from lacuna_mcp_server.models.finding_models import (
    Confidence,
)
from lacuna_mcp_server.utils.finding_store import FindingStore
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# Primary findings store, keyed by ID (TG-001, TG-002, ...).
# Populated by _detect_gaps auto-detection and manual _add_finding calls.
# Consumed by tools/ranking.py (Phase 8) and comprehensive_exporter (Phase 9).
# Cleared via _clear_findings(). Separate from deep_checks._deep_check_findings.
_store = FindingStore("TG")

# Alias so `from lacuna_mcp_server.tools.gap_detector import _findings`
# continues to work in 7+ other modules that read this dict directly.
_findings = _store.findings


# ──────────────────────────────────────────────
# CRUD operations
# ──────────────────────────────────────────────


def _add_finding(
    category: str,
    title: str,
    summary: str,
    gap_type: str,
    risk: int = 1,
    confidence: str = "medium",
    recommended_action: str = "",
    evidence_files: list[str] | None = None,
    rule_id: str = "manual",
    why: str = "",
    fix: str = "",
    symbol: str = "",
    blocking: bool = False,
    source: str = "tool",
    line: int | None = None,
) -> str:
    """Create a Finding and store it in _findings.

    Used by both auto-detection sub-detectors and the manual add_finding MCP
    tool. Converts raw string arguments to enum values via Pydantic validation -
    invalid category/gap_type/confidence strings will raise ValueError.

    Args:
        category: FindingCategory value string (e.g. "unit", "integration", "ci").
            Must match a FindingCategory enum value.
        title: Short human-readable title for the finding.
        summary: Detailed description of the gap and why it matters.
        gap_type: GapType value string (e.g. "missing", "weak", "redundant").
            Must match a GapType enum value.
        risk: Risk score 1-5, where 5 is highest business impact. Defaults to 1.
        confidence: Confidence level string ("low", "medium", "high").
        recommended_action: Suggested remediation step for the LLM/user.
        evidence_files: File paths that support this finding.
        rule_id: Stable rule identifier used for the fingerprint and hints.
        why: One-line reason this finding matters.
        fix: Concrete fix; auto-detectors always set it.
        symbol: Symbol or test name for rules that target one.
        blocking: True only for deterministic high-confidence rules.
        source: "tool" for detectors (default) or "model" for findings an
            agent adds through the MCP tool; model findings never block.
        line: 1-based line for the finding's location; defaults to 1.

    Returns:
        Confirmation string with the assigned finding ID.

    Side effects:
        Adds a new Finding to _findings and increments _next_finding_id.
    """
    fid = _store.add(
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
        source=source,
        line=line,
    )
    return f"Added finding {fid}: {title}"


def _get_finding(finding_id: str) -> str:
    """Retrieve a single finding's details as markdown.

    Justification: The LLM needs to inspect individual findings to decide
    whether to keep, update, or delete them after auto-detection.

    Args:
        finding_id: The TG-xxx ID to look up.

    Returns:
        Markdown-formatted finding details, or an error string if not found.
    """
    f = _store.get(finding_id)
    if not f:
        return f"Error: finding {finding_id} not found."

    lines = [
        f"# {f.id}: {f.title}",
        "",
        f"- **Category**: {f.category.value}",
        f"- **Gap Type**: {f.gap_type.value}",
        f"- **Risk**: {f.risk}",
        f"- **Confidence**: {f.confidence.value}",
        f"- **Summary**: {f.summary}",
    ]
    if f.evidence.files:
        lines.append(f"- **Evidence files**: {', '.join(f.evidence.files)}")
    if f.recommended_action:
        lines.append(f"- **Action**: {f.recommended_action}")
    return "\n".join(lines)


def _update_finding(finding_id: str, **kwargs: object) -> str:
    """Update fields on an existing finding via setattr.

    Justification: The LLM may need to adjust auto-detected findings - e.g.
    changing risk scores after reviewing evidence, or updating summaries with
    additional context. Using kwargs + setattr keeps this flexible without
    needing a parameter for every Finding field.

    Args:
        finding_id: The TG-xxx ID to update.
        **kwargs: Field name/value pairs to set. Only non-None values with
            matching attribute names on Finding are applied. Invalid field
            names are silently ignored (hasattr check).

    Returns:
        Confirmation string, or error if finding not found.

    Side effects:
        Mutates the Finding object in _findings in place.
    """
    f = _findings.get(finding_id)
    if not f:
        return f"Error: finding {finding_id} not found."

    for key, value in kwargs.items():
        if value is not None and hasattr(f, key):
            setattr(f, key, value)
    return f"Updated finding {finding_id}."


def _delete_finding(finding_id: str) -> str:
    """Remove a finding from _findings.

    Justification: Auto-detection produces false positives. The LLM needs
    to be able to remove them so they don't pollute scoring and reports.

    Args:
        finding_id: The TG-xxx ID to delete.

    Returns:
        Confirmation string, or error if finding not found.

    Side effects:
        Removes the Finding from _findings. Does not decrement _next_finding_id
        (IDs are never reused to maintain stable references).
    """
    if not _store.delete(finding_id):
        return f"Error: finding {finding_id} not found."
    return f"Deleted finding {finding_id}."


def _list_findings(
    category: str | None = None,
    gap_type: str | None = None,
    confidence: str | None = None,
) -> str:
    """List findings with optional filters.

    Justification: The LLM needs to see all findings at a glance to plan
    triage, and filtering by category/gap_type/confidence helps focus on
    specific areas (e.g. "show me all missing unit test findings").

    Args:
        category: Optional FindingCategory value to filter by.
        gap_type: Optional GapType value to filter by.
        confidence: Optional Confidence value to filter by.

    Returns:
        Markdown-formatted list of matching findings, or "No findings found."
    """
    entries = list(_findings.values())
    if category:
        entries = [f for f in entries if f.category.value == category]
    if gap_type:
        entries = [f for f in entries if f.gap_type.value == gap_type]
    if confidence:
        entries = [f for f in entries if f.confidence.value == confidence]

    if not entries:
        return "No findings found."

    lines = [f"# Findings ({len(entries)})", ""]
    for f in entries:
        lines.append(f"- **{f.id}** [{f.gap_type.value}] {f.title} (risk:{f.risk}, {f.confidence.value})")
    return "\n".join(lines)


def _clear_findings() -> str:
    """Reset all findings and the ID counter.

    Called when the user wants to re-run gap detection from scratch. Does not
    affect deep_checks._deep_check_findings - the two stores are independent.

    Returns:
        Confirmation string.

    Side effects:
        Clears _findings dict and resets _next_finding_id to 1.
    """

    _store.clear()
    return "Findings cleared."


# ──────────────────────────────────────────────
# Auto-detection
# ──────────────────────────────────────────────


def _detect_gaps() -> str:
    """Run all automatic gap detection sub-detectors.

    Orchestrates three detection passes in sequence:
    1. Unmapped sources - files with no test mapping (MISSING gaps)
    2. Low coverage - files below 50% line coverage (WEAK gaps)
    3. Weak branch coverage - high line but low branch coverage (WEAK gaps)

    Each sub-detector reads cross-module state from coverage_analyzer and
    test_inventory via deferred imports. New findings accumulate alongside
    any existing findings (no clearing before detection).

    Justification: Running all three detectors together is the common case
    for Phase 5. Individual sub-detectors are private because the LLM
    doesn't need to call them separately - it can filter results via
    list_findings instead.

    Returns:
        Markdown summary with count of new findings detected.

    Side effects:
        Adds findings to _findings via _add_finding calls in sub-detectors.
    """
    count_before = len(_findings)

    _detect_unmapped_sources()
    _detect_low_coverage()
    _detect_weak_branch_coverage()
    _detect_incidental_coverage()

    new_count = len(_findings) - count_before
    return f"# Gap Detection Complete\n\nDetected {new_count} new finding(s). Total: {len(_findings)}."


# Folders whose files are not product code: their own tests, docs builds
# and examples. "No test for this file" there is noise (LCN-9 item 10).
_NON_PRODUCT_DIRS: frozenset[str] = frozenset({"test", "tests", "docs", "doc", "examples", "example"})
# Files that hold test setup rather than code under test.
_NON_PRODUCT_FILES: frozenset[str] = frozenset({"conftest.py"})


def _has_nothing_to_test(file_path: str) -> bool:
    """Return True when a source file is not worth a "no test" finding.

    Skips files under test, docs or example folders, pytest conftest files,
    and Python files with no executable statements: a module made only of a
    docstring, imports, `pass` and dunder assignments (`__all__`, ...), the
    usual `__init__.py`. Anything unreadable or unparsable counts as code,
    so a finding is never dropped by accident.

    Args:
        file_path: Source path relative to the project's repo_root.

    Returns:
        True if the file should be skipped by the unmapped-source check.
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    rel = Path(file_path)
    if rel.name in _NON_PRODUCT_FILES or any(p.lower() in _NON_PRODUCT_DIRS for p in rel.parts[:-1]):
        return True
    if rel.suffix != ".py":
        return False
    try:
        tree = ast.parse((Path(_project_context.repo_root or ".") / rel).read_text(errors="ignore"))
    except (OSError, SyntaxError, ValueError):
        return False
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Pass)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # docstring or bare literal
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and all(
            isinstance(t, ast.Name) and t.id.startswith("__") and t.id.endswith("__") for t in targets
        ):
            continue
        return False
    return True


def _detect_unmapped_sources() -> None:
    """Create MISSING findings for source files with no test mapping.

    A source file is "unmapped" if it doesn't appear in coverage_analyzer's
    _source_to_test_map, meaning no test file was matched to it via naming
    conventions. This is the most basic gap - code with zero test coverage intent.

    Side effects:
        Reads from coverage_analyzer._source_to_test_map and
        test_inventory._source_entries (cross-module state).
        Adds MISSING findings to _findings.
    """
    # Deferred imports to read cross-module state at call time.
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages, _source_to_test_map
    from lacuna_mcp_server.tools.test_inventory import _source_entries

    for se in _source_entries.values():
        # A file is mapped by name (static map) or by coverage: any executed
        # line means some test runs it (LCN-9 item 8). Low coverage is the
        # job of lacuna-low-coverage, not of this rule.
        covered = se.file_path in _file_coverages and _file_coverages[se.file_path].lines_covered > 0
        if se.file_path not in _source_to_test_map and not covered and not _has_nothing_to_test(se.file_path):
            _add_finding(
                category="unit",
                title=f"No test for {se.file_path}",
                summary=f"Source file {se.file_path} has no mapped test file.",
                gap_type="missing",
                risk=2,
                confidence="medium",
                recommended_action=f"Create a test file for {se.file_path}",
                evidence_files=[se.file_path],
                rule_id="lacuna-unmapped-source",
                why=f"No test maps to {se.file_path} by name or coverage.",
                fix=f"Create a test file that imports and exercises {se.file_path}.",
            )


def _detect_low_coverage() -> None:
    """Create WEAK findings for files with line coverage below 50%.

    The 50% threshold is deliberately low - it catches only the worst cases.
    Files between 50-80% are not flagged here because they may be adequately
    tested for their risk level. R-QPS v2 ranking (tools/ranking.py) weighs
    them by impact and likelihood later.

    Side effects:
        Reads from coverage_analyzer._file_coverages (cross-module state).
        Adds WEAK findings to _findings.
    """
    # Deferred import to read coverage state populated in Phases 3-4.
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages

    for fc in _file_coverages.values():
        if fc.line_rate < 0.5:
            _add_finding(
                category="unit",
                title=f"Low coverage: {fc.file_path} ({fc.line_rate:.0%})",
                summary=f"Line coverage is {fc.line_rate:.0%}, below 50% threshold.",
                gap_type="weak",
                risk=3,
                confidence="high",
                recommended_action="Add tests to improve line coverage",
                evidence_files=[fc.file_path],
                rule_id="lacuna-low-coverage",
                why=f"Line coverage is {fc.line_rate:.0%}, below the 50% floor.",
                fix=f"Add tests for {fc.file_path} that cover its main branches.",
            )


def _detect_weak_branch_coverage() -> None:
    """Create WEAK findings for files with high line but low branch coverage.

    Targets files with >=70% line coverage but <50% branch coverage. This
    pattern indicates tests that exercise the happy path but skip error
    handling, edge cases, and conditional branches - a common "coverage
    theater" problem.

    Branch rate of -1.0 means branch data is unavailable (e.g. LCOV without
    BRDA lines), so we skip those files (the 0 <= check excludes -1.0).

    Side effects:
        Reads from coverage_analyzer._file_coverages (cross-module state).
        Adds WEAK findings to _findings.
    """
    # Deferred import to read coverage state populated in Phases 3-4.
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages

    for fc in _file_coverages.values():
        # branch_rate == -1.0 means no branch data available; skip those.
        if fc.line_rate >= 0.7 and 0 <= fc.branch_rate < 0.5:
            _add_finding(
                category="unit",
                title=f"Weak branches: {fc.file_path}",
                summary=f"Line coverage {fc.line_rate:.0%} but branch coverage only {fc.branch_rate:.0%}.",
                gap_type="weak",
                risk=3,
                confidence="medium",
                recommended_action="Add branch/path coverage tests",
                evidence_files=[fc.file_path],
                rule_id="lacuna-weak-branches",
                why=(
                    f"Line coverage is {fc.line_rate:.0%} but branch coverage is "
                    f"{fc.branch_rate:.0%}; error paths are untested."
                ),
                fix=f"Add tests for the untaken branches in {fc.file_path}.",
            )


# ──────────────────────────────────────────────
# Incidental coverage detection (per-test data)
# ──────────────────────────────────────────────


def _detect_incidental_coverage() -> None:
    """Create WEAK findings for files covered only by non-targeting tests.

    Uses per-test coverage data (from coverage.py with show_contexts) to
    identify files where all covering tests are unrelated - meaning the
    coverage is incidental (side effect of testing something else).

    A file is incidentally covered if:
    1. Per-test data exists for it (_file_to_tests has entries)
    2. None of the covering tests target it by name (no stem match)

    This is a stronger signal than "unmapped" because the file IS executed,
    but no test intentionally validates its behavior.

    Side effects:
        Reads from coverage_analyzer._file_to_tests (cross-module state).
        Adds WEAK findings to _findings. Skips if no per-test data loaded.
    """
    from pathlib import Path as _Path

    from lacuna_mcp_server.tools.coverage_analyzer import _file_to_tests

    # Skip entirely if no per-test data has been ingested
    if not _file_to_tests:
        return

    for file_path, tests in _file_to_tests.items():
        stem = _Path(file_path).stem  # e.g., "db" from "src/db.py"
        # Check if any covering test targets this file by name
        has_targeted_test = any(stem in t for t in tests)
        if not has_targeted_test:
            covering_preview = ", ".join(tests[:3])
            _add_finding(
                category="unit",
                title=f"Incidental coverage: {file_path}",
                summary=(
                    f"File is covered only by unrelated tests ({covering_preview}). "
                    f"Coverage is incidental - no test intentionally validates this code."
                ),
                gap_type="weak",
                risk=2,
                confidence="medium",
                recommended_action=f"Add a dedicated test file targeting {file_path}",
                evidence_files=[file_path],
                rule_id="lacuna-incidental-coverage",
                why=(
                    f"Only unrelated tests ({covering_preview}) execute {file_path}; "
                    "no test targets it."
                ),
                fix=f"Add a test file that imports and asserts on {file_path}.",
            )


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register gap detector tools with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules in tools/.
    Exposes the full CRUD surface (add/get/update/delete/list/clear) plus the
    auto-detection entry point. Each tool is a thin async wrapper around the
    underscore-prefixed core logic functions above.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 7 tools on the MCP server.
    """

    @mcp.tool()
    async def detect_gaps(ctx: Context) -> str:
        """Run automatic gap detection using inventory and coverage data.

        Identifies unmapped source files, low-coverage files, and files
        with weak branch coverage. Creates findings with evidence and R-QPS tags.
        Requires Phase 2 (inventory) and optionally Phase 3-4 (coverage) data.
        """
        return _detect_gaps()

    @mcp.tool()
    async def add_finding(
        ctx: Context,
        category: str,
        title: str,
        summary: str,
        gap_type: str,
        risk: int = 1,
        confidence: str = "medium",
        recommended_action: str = "",
    ) -> str:
        """Manually add a testing gap finding.

        Use this for gaps that auto-detection missed. Category must be one of:
        unit, integration, e2e, regression, performance, fuzzing, flakiness, data_env, ci.
        Gap type must be: missing, weak, redundant, brittle, slow, misconfigured.
        """
        # An agent added this finding, so the contract marks it `model`
        # (LCN-9 item 15); model findings can never fail the scan gate.
        return _add_finding(category, title, summary, gap_type, risk, confidence, recommended_action, source="model")

    @mcp.tool()
    async def get_finding(ctx: Context, finding_id: str) -> str:
        """Get detailed information about a specific finding.

        Shows category, gap type, risk, confidence, summary, evidence, and action.
        """
        return _get_finding(finding_id)

    @mcp.tool()
    async def update_finding(
        ctx: Context,
        finding_id: str,
        title: str | None = None,
        summary: str | None = None,
        risk: int | None = None,
        confidence: str | None = None,
        recommended_action: str | None = None,
    ) -> str:
        """Update fields on an existing finding.

        Only provided fields are updated. Use this to adjust auto-detected findings.
        """
        kwargs: dict[str, object] = {}
        if title is not None:
            kwargs["title"] = title
        if summary is not None:
            kwargs["summary"] = summary
        if risk is not None:
            kwargs["risk"] = risk
        if confidence is not None:
            kwargs["confidence"] = Confidence(confidence)
        if recommended_action is not None:
            kwargs["recommended_action"] = recommended_action
        return _update_finding(finding_id, **kwargs)

    @mcp.tool()
    async def delete_finding(ctx: Context, finding_id: str) -> str:
        """Delete a finding by ID.

        Use this to remove false positives or duplicate findings.
        """
        return _delete_finding(finding_id)

    @mcp.tool()
    async def list_findings(
        ctx: Context,
        category: str | None = None,
        gap_type: str | None = None,
        confidence: str | None = None,
    ) -> str:
        """List all findings, optionally filtered by category, gap type, or confidence.

        Shows finding ID, gap type, title, risk, and confidence for each entry.
        """
        return _list_findings(category=category, gap_type=gap_type, confidence=confidence)

    @mcp.tool()
    async def clear_findings(ctx: Context) -> str:
        """Clear all findings and reset IDs.

        Use this to re-run gap detection from scratch.
        """
        return _clear_findings()
