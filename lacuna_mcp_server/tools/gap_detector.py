"""Gap detector tools for Phase 5 of the audit workflow.

Provides automatic gap detection from inventory and coverage data,
plus CRUD operations on findings. The detect_gaps function identifies
unmapped source files, low-coverage files, and weakly-covered files,
creating Finding objects with evidence and R-QPS tags.

Global state: _findings dict keyed by finding ID (TG-001, TG-002, ...).
Reset via _clear_findings().

See also: models/finding_models.py for the Finding model.
"""

from __future__ import annotations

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

_findings: dict[str, Finding] = {}
_next_finding_id: int = 1


def _gen_finding_id() -> str:
    """Generate next sequential finding ID (TG-001, TG-002, ...)."""
    global _next_finding_id
    fid = f"TG-{_next_finding_id:03d}"
    _next_finding_id += 1
    return fid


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
) -> str:
    """Add a finding manually.

    Args:
        category: FindingCategory value.
        title: Short title.
        summary: Detailed description.
        gap_type: GapType value.
        risk: Risk score 1-5.
        confidence: Confidence level.
        recommended_action: Suggested fix.
        evidence_files: Optional list of file paths as evidence.

    Returns:
        Confirmation with finding ID.
    """
    fid = _gen_finding_id()
    evidence = Evidence(files=evidence_files or [])
    _findings[fid] = Finding(
        id=fid,
        category=FindingCategory(category),
        title=title,
        summary=summary,
        gap_type=GapType(gap_type),
        risk=risk,
        confidence=Confidence(confidence),
        recommended_action=recommended_action,
        evidence=evidence,
        rqps=RQPSTags(risk=risk),
    )
    return f"Added finding {fid}: {title}"


def _get_finding(finding_id: str) -> str:
    """Get details of a specific finding.

    Returns:
        Markdown-formatted finding details or error.
    """
    f = _findings.get(finding_id)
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
    """Update fields on an existing finding.

    Args:
        finding_id: ID of the finding to update.
        **kwargs: Fields to update (title, summary, risk, etc.).

    Returns:
        Confirmation or error.
    """
    f = _findings.get(finding_id)
    if not f:
        return f"Error: finding {finding_id} not found."

    for key, value in kwargs.items():
        if value is not None and hasattr(f, key):
            setattr(f, key, value)
    return f"Updated finding {finding_id}."


def _delete_finding(finding_id: str) -> str:
    """Delete a finding.

    Returns:
        Confirmation or error.
    """
    if finding_id not in _findings:
        return f"Error: finding {finding_id} not found."
    del _findings[finding_id]
    return f"Deleted finding {finding_id}."


def _list_findings(
    category: str | None = None,
    gap_type: str | None = None,
    confidence: str | None = None,
) -> str:
    """List findings with optional filters.

    Returns:
        Markdown-formatted list.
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
    """Reset all findings.

    Returns:
        Confirmation.
    """
    global _next_finding_id
    _findings.clear()
    _next_finding_id = 1
    return "Findings cleared."


# ──────────────────────────────────────────────
# Auto-detection
# ──────────────────────────────────────────────


def _detect_gaps() -> str:
    """Automatically detect testing gaps from inventory and coverage data.

    Checks for:
    1. Source files with no test mapping (MISSING)
    2. Files with low line coverage (WEAK)
    3. Files with high line but low branch coverage (WEAK)

    Returns:
        Markdown summary of detected gaps.
    """
    count_before = len(_findings)

    _detect_unmapped_sources()
    _detect_low_coverage()
    _detect_weak_branch_coverage()

    new_count = len(_findings) - count_before
    return f"# Gap Detection Complete\n\nDetected {new_count} new finding(s). Total: {len(_findings)}."


def _detect_unmapped_sources() -> None:
    """Create MISSING findings for source files with no test mapping."""
    from lacuna_mcp_server.tools.coverage_analyzer import _source_to_test_map
    from lacuna_mcp_server.tools.test_inventory import _source_entries

    for se in _source_entries.values():
        if se.file_path not in _source_to_test_map:
            _add_finding(
                category="unit",
                title=f"No test for {se.file_path}",
                summary=f"Source file {se.file_path} has no mapped test file.",
                gap_type="missing",
                risk=2,
                confidence="medium",
                recommended_action=f"Create a test file for {se.file_path}",
                evidence_files=[se.file_path],
            )


def _detect_low_coverage() -> None:
    """Create WEAK findings for files with line coverage below 50%."""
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
            )


def _detect_weak_branch_coverage() -> None:
    """Create WEAK findings for files with high line but low branch coverage."""
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages

    for fc in _file_coverages.values():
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
            )


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register gap detector tools with the MCP server.

    Args:
        mcp: The FastMCP server instance.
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
        return _add_finding(category, title, summary, gap_type, risk, confidence, recommended_action)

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
