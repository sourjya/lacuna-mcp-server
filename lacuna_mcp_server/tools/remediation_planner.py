"""Remediation planner tools for Phase 8 of the audit workflow.

This module generates actionable remediation outputs from scored findings:
prioritized remediation plans (NOW/NEXT/LATER tiers), test templates for
top findings, PR checklists, and assumption tracking.

Architecture role:
    Sits at the end of the Phase 8 pipeline, downstream of the scoring engine.
    Reads findings from gap_detector (cross-module dependency via deferred import)
    and scoring results (priority_score on each Finding) to produce developer-facing
    outputs. Does not own findings - only reads them. Owns only the _assumptions list.

Key design decisions:
    - Findings are imported lazily from gap_detector to avoid circular imports and
      to ensure we always read the latest scored state.
    - Tier thresholds (NOW >= 3.5, NEXT >= 2.5, LATER < 2.5) align with the
      scoring engine's 1.0-5.0 output range. These must stay in sync with
      scoring_engine.py tier labels.
    - Assumptions are a simple append-only list because they are free-text audit
      notes, not structured data requiring indexing.

See also: docs/architecture/master-spec.md section 6.9
See also: scoring_engine.py for the priority_score formula that feeds this module.
See also: gap_detector.py for the _findings dict consumed here.
"""

from __future__ import annotations

from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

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


def _generate_remediation_plan() -> str:
    """Create a prioritized remediation plan from scored findings.

    Organizes findings into three tiers based on priority_score thresholds:
    NOW (>= 3.5), NEXT (>= 2.5), LATER (< 2.5). These thresholds match
    the tier labels used in scoring_engine._score_all_findings().

    Justification:
        Three-tier bucketing gives teams a clear sprint-level action plan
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

    sorted_f = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)

    from lacuna_mcp_server.tools.scoring_engine import TIER_NEXT_THRESHOLD, TIER_NOW_THRESHOLD

    now = [f for f in sorted_f if f.priority_score >= TIER_NOW_THRESHOLD]
    nxt = [f for f in sorted_f if TIER_NEXT_THRESHOLD <= f.priority_score < TIER_NOW_THRESHOLD]
    later = [f for f in sorted_f if f.priority_score < TIER_NEXT_THRESHOLD]

    lines = ["# Remediation Plan", ""]

    lines.append(f"## NOW - Fix This Sprint ({len(now)})")
    for f in now:
        lines.append(f"- **{f.id}** {f.title} (score: {f.priority_score:.1f})")
        if f.recommended_action:
            lines.append(f"  - Action: {f.recommended_action}")

    lines.append(f"\n## NEXT - Schedule Next Sprint ({len(nxt)})")
    for f in nxt:
        lines.append(f"- **{f.id}** {f.title} (score: {f.priority_score:.1f})")

    lines.append(f"\n## LATER - Backlog ({len(later)})")
    for f in later:
        lines.append(f"- **{f.id}** {f.title} (score: {f.priority_score:.1f})")

    return "\n".join(lines)


def _generate_test_templates() -> str:
    """Produce suggested test skeletons for the top-priority findings.

    Generates basic Python test file templates for the 5 highest-scored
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

    sorted_f = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)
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
    """Produce a PR checklist based on findings above the NEXT threshold.

    Creates a markdown checklist that developers can paste into pull requests
    to ensure testing gaps are addressed before merging. Only includes findings
    with priority_score >= 2.5 (NOW + NEXT tiers) to keep the checklist
    actionable rather than exhaustive.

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
    from lacuna_mcp_server.tools.scoring_engine import TIER_NEXT_THRESHOLD

    sorted_f = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)

    lines = ["# PR Checklist", "", "Before merging, verify:", ""]
    for f in sorted_f:
        # Only include NOW and NEXT tier findings (>= TIER_NEXT_THRESHOLD)
        if f.priority_score >= TIER_NEXT_THRESHOLD:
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
        """Generate a prioritized remediation plan from scored findings.

        Organizes findings into NOW/NEXT/LATER tiers based on priority score.
        Requires findings to be scored first (score_all_findings).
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
