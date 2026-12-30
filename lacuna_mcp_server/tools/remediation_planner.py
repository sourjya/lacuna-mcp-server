"""Remediation planner tools for Phase 8 of the audit workflow.

This module generates actionable remediation outputs from ranked findings:
prioritized remediation plans (NOW/NEXT/CHECK/LATER tiers), test templates for
top findings, PR checklists, and assumption tracking.

Architecture role:
    Sits at the end of the Phase 8 pipeline, downstream of R-QPS v2 ranking.
    Reads findings from gap_detector (cross-module dependency via deferred import)
    and their v2 tier and exposure (set by tools/ranking.py) to produce
    developer-facing outputs. Does not own findings - only reads them. Owns only the _assumptions list.

Key design decisions:
    - Findings are imported lazily from gap_detector to avoid circular imports and
      to ensure we always read the latest ranked state.
    - Tiers come from the finding itself (ADR-001); this module sets no
      thresholds of its own. Order is ranking.rank_key: tier, then exposure.
    - Assumptions are a simple append-only list because they are free-text audit
      notes, not structured data requiring indexing.

See also: docs/architecture/master-spec.md section 6.9
See also: tools/ranking.py and docs/decisions/ADR-001-r-qps-v2.md for the tiers.
See also: gap_detector.py for the _findings dict consumed here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

if TYPE_CHECKING:
    from lacuna_mcp_server.models.finding_models import Finding

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# Append-only list of free-text assumptions documented during the audit.
# These capture context the auditor observed but cannot verify automatically
# (e.g., "E2E tests run nightly", "Coverage reports are from main branch").
# Cleared only by _clear_remediation(). No size limit enforced.
_assumptions: list[str] = []


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _exposure_label(finding: Finding) -> str:
    """Return "exposure: N", or "unranked" when no scan has ranked the finding."""
    return f"exposure: {finding.exposure}" if finding.tier else "unranked"


def _generate_remediation_plan() -> str:
    """Create a prioritized remediation plan from ranked findings.

    Groups findings by their R-QPS v2 tier: NOW, NEXT, CHECK (a would-be
    NOW or NEXT a person must confirm) and LATER. Findings no scan has
    ranked go under LATER, marked "unranked".

    Justification:
        Tier bucketing gives teams a clear sprint-level action plan
        without overwhelming them with a flat ranked list.

    Returns:
        Markdown-formatted remediation plan with findings grouped by tier.

    Side effects:
        None - reads findings but does not mutate them.
    """
    # Deferred import to avoid circular dependency with gap_detector module.
    # gap_detector owns _findings; we only read them here.
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "No findings to remediate."

    from lacuna_mcp_server.tools.ranking import rank_key

    sorted_f = sorted(_findings.values(), key=rank_key)
    now = [f for f in sorted_f if f.tier == "NOW"]
    nxt = [f for f in sorted_f if f.tier == "NEXT"]
    check = [f for f in sorted_f if f.tier == "CHECK"]
    later = [f for f in sorted_f if f.tier not in ("NOW", "NEXT", "CHECK")]

    lines = ["# Remediation Plan", ""]

    lines.append(f"## NOW - Fix This Sprint ({len(now)})")
    for f in now:
        lines.append(f"- **{f.id}** {f.title} ({_exposure_label(f)})")
        if f.recommended_action:
            lines.append(f"  - Action: {f.recommended_action}")

    lines.append(f"\n## NEXT - Schedule Next Sprint ({len(nxt)})")
    for f in nxt:
        lines.append(f"- **{f.id}** {f.title} ({_exposure_label(f)})")

    lines.append(f"\n## CHECK - Confirm Before Acting ({len(check)})")
    for f in check:
        lines.append(f"- **{f.id}** {f.title} ({_exposure_label(f)})")

    lines.append(f"\n## LATER - Backlog ({len(later)})")
    for f in later:
        lines.append(f"- **{f.id}** {f.title} ({_exposure_label(f)})")

    return "\n".join(lines)


def _generate_test_templates() -> str:
    """Produce suggested test skeletons for the top-priority findings.

    Generates basic Python test file templates for the 5 highest-ranked
    findings to give developers a concrete starting point rather than
    just a list of gaps.

    Justification:
        Developers are more likely to act on findings when given a
        ready-to-fill template rather than an abstract recommendation.

    Returns:
        Markdown with fenced code blocks containing test stubs.

    Side effects:
        None - reads findings but does not mutate them.
    """
    # Deferred import - see _generate_remediation_plan for rationale
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "No findings - no templates to generate."

    from lacuna_mcp_server.tools.ranking import rank_key

    sorted_f = sorted(_findings.values(), key=rank_key)
    top = sorted_f[:5]  # Cap at 5 to keep output manageable for LLM context windows

    lines = ["# Suggested Test Templates", ""]
    for f in top:
        lines.append(f"## {f.id}: {f.title}")
        lines.append("")
        if f.evidence.files:
            # Use the first evidence file to derive a meaningful test function name
            source = f.evidence.files[0]
            test_name = f"test_{source.split('/')[-1].replace('.py', '').replace('.ts', '').replace('.js', '')}"
            lines.append(f"```python\ndef {test_name}():")
            lines.append(f'    """Test for {source} - {f.gap_type.value} gap."""')
            lines.append(f"    # TODO: {f.recommended_action or 'Add test implementation'}")
            lines.append("    pass\n```")
        else:
            lines.append(f"- Action: {f.recommended_action or 'Add tests'}")
        lines.append("")

    return "\n".join(lines)


def _generate_pr_checklist() -> str:
    """Produce a PR checklist from NOW and NEXT tier findings.

    Creates a markdown checklist that developers can paste into pull requests
    to ensure testing gaps are addressed before merging. Only includes NOW and
    NEXT tier findings to keep the checklist actionable rather than
    exhaustive; CHECK findings wait for a person to confirm them first.

    Justification:
        PR checklists are a lightweight enforcement mechanism that integrates
        into existing developer workflows without requiring new tooling.

    Returns:
        Markdown checklist with unchecked boxes for each qualifying finding,
        plus any documented assumptions.

    Side effects:
        None - reads findings and _assumptions but does not mutate them.
    """
    # Deferred import - see _generate_remediation_plan for rationale
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.ranking import rank_key

    sorted_f = sorted(_findings.values(), key=rank_key)

    lines = ["# PR Checklist", "", "Before merging, verify:", ""]
    for f in sorted_f:
        if f.tier in ("NOW", "NEXT"):
            lines.append(f"- [ ] {f.id}: {f.title}")

    if _assumptions:
        lines.append("\n## Assumptions")
        for a in _assumptions:
            lines.append(f"- {a}")

    return "\n".join(lines)


def _add_assumption(description: str) -> str:
    """Document an assumption about the test landscape.

    Assumptions capture context that the auditor observed but cannot verify
    automatically. They are included in PR checklists and exported reports
    so reviewers understand the audit's boundary conditions.

    Justification:
        Audit findings are only meaningful within the context of what was
        assumed. Making assumptions explicit prevents misinterpretation.

    Args:
        description: Free-text assumption (e.g., "Coverage reports are from main branch").

    Returns:
        Confirmation string echoing the added assumption.

    Side effects:
        Appends to module-level _assumptions list.
    """
    _assumptions.append(description)
    return f"Added assumption: {description}"


def _list_assumptions() -> str:
    """List all documented assumptions.

    Justification:
        Allows the LLM and user to review what assumptions have been
        recorded before generating final outputs.

    Returns:
        Numbered markdown list of assumptions, or a message if none exist.
    """
    if not _assumptions:
        return "No assumptions documented."
    lines = ["# Assumptions", ""]
    for i, a in enumerate(_assumptions, 1):
        lines.append(f"{i}. {a}")
    return "\n".join(lines)


def _clear_remediation() -> str:
    """Reset remediation state (assumptions only - findings are owned by gap_detector).

    Justification:
        Findings live in gap_detector and are cleared there. This module
        only owns _assumptions, so that is all we clear here.

    Returns:
        Confirmation string.

    Side effects:
        Clears the module-level _assumptions list.
    """
    _assumptions.clear()
    return "Remediation state cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register remediation planner tools with the MCP server.

    Exposes five tools for Phase 8: plan generation, test templates,
    PR checklist, and assumption management. These are the final
    developer-facing outputs of the audit workflow.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 5 tool handlers on the provided MCP server.
    """

    @mcp.tool()
    async def generate_remediation_plan(ctx: Context) -> str:
        """Generate a prioritized remediation plan from ranked findings.

        Organizes findings into NOW/NEXT/CHECK/LATER tiers (R-QPS v2).
        Run execute_full_audit or the scan first so findings are ranked.
        """
        return _generate_remediation_plan()

    @mcp.tool()
    async def generate_test_templates(ctx: Context) -> str:
        """Generate suggested test skeletons for top-priority findings.

        Produces basic test file templates as a starting point for developers.
        """
        return _generate_test_templates()

    @mcp.tool()
    async def generate_pr_checklist(ctx: Context) -> str:
        """Generate a PR checklist based on findings.

        Creates a markdown checklist for PRs to ensure testing gaps are addressed.
        """
        return _generate_pr_checklist()

    @mcp.tool()
    async def add_assumption(ctx: Context, description: str) -> str:
        """Document an assumption about the test landscape.

        Use this to record assumptions made during the audit, such as
        'E2E tests are run nightly' or 'Coverage reports are from main branch'.
        """
        return _add_assumption(description)

    @mcp.tool()
    async def list_assumptions(ctx: Context) -> str:
        """List all documented assumptions about the test landscape."""
        return _list_assumptions()
