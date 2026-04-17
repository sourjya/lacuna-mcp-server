"""Remediation planner tools for Phase 8 of the audit workflow.

Generates prioritized remediation plans (NOW/NEXT/LATER tiers),
test templates for top findings, PR checklists, and manages
assumptions about the test landscape.

See also: docs/architecture/master-spec.md section 6.9
"""

from __future__ import annotations

from mcp.server.fastmcp import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

_assumptions: list[str] = []


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _generate_remediation_plan() -> str:
    """Create a prioritized remediation plan from scored findings.

    Organizes findings into NOW (>= 4.0), NEXT (>= 2.5), LATER (< 2.5)
    tiers based on priority_score.

    Returns:
        Markdown-formatted remediation plan.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "No findings to remediate."

    sorted_f = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)
    now = [f for f in sorted_f if f.priority_score >= 4.0]
    nxt = [f for f in sorted_f if 2.5 <= f.priority_score < 4.0]
    later = [f for f in sorted_f if f.priority_score < 2.5]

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
    """Produce suggested test skeletons for top-priority findings.

    Generates basic test file templates for the highest-scored findings
    to give developers a starting point.

    Returns:
        Markdown with test templates.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "No findings - no templates to generate."

    sorted_f = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)
    top = sorted_f[:5]  # Top 5 findings

    lines = ["# Suggested Test Templates", ""]
    for f in top:
        lines.append(f"## {f.id}: {f.title}")
        lines.append("")
        if f.evidence.files:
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
    """Produce a PR checklist based on findings.

    Creates a markdown checklist that developers can paste into PRs
    to ensure testing gaps are addressed.

    Returns:
        Markdown checklist.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "# PR Checklist\n\nNo findings - checklist is empty."

    sorted_f = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)

    lines = ["# PR Checklist", "", "Before merging, verify:", ""]
    for f in sorted_f:
        if f.priority_score >= 2.5:
            lines.append(f"- [ ] {f.id}: {f.title}")

    if _assumptions:
        lines.append("\n## Assumptions")
        for a in _assumptions:
            lines.append(f"- {a}")

    return "\n".join(lines)


def _add_assumption(description: str) -> str:
    """Document an assumption about the test landscape.

    Args:
        description: The assumption text.

    Returns:
        Confirmation.
    """
    _assumptions.append(description)
    return f"Added assumption: {description}"


def _list_assumptions() -> str:
    """List all documented assumptions.

    Returns:
        Markdown list of assumptions.
    """
    if not _assumptions:
        return "No assumptions documented."
    lines = ["# Assumptions", ""]
    for i, a in enumerate(_assumptions, 1):
        lines.append(f"{i}. {a}")
    return "\n".join(lines)


def _clear_remediation() -> str:
    """Reset remediation state (assumptions only - findings are in gap_detector)."""
    _assumptions.clear()
    return "Remediation state cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register remediation planner tools."""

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
