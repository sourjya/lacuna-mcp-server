"""Scoring engine for Phase 8 of the audit workflow.

Applies a weighted priority formula to all findings to produce a
priority_score (1.0-5.0) that determines remediation order.

Formula: priority_score = w_risk*risk + w_usage*usage + w_complexity*complexity
         + w_testability*testability + w_roi*roi

Weights are configurable and must sum to 1.0.

See also: docs/architecture/master-spec.md section 8
"""

from __future__ import annotations

from mcp.server.fastmcp import Context, FastMCP

# ──────────────────────────────────────────────
# Default weights - must sum to 1.0
# ──────────────────────────────────────────────

DEFAULT_WEIGHTS: dict[str, float] = {
    "risk": 0.30,
    "usage": 0.20,
    "complexity": 0.15,
    "testability": 0.15,
    "roi": 0.20,
}

_weights: dict[str, float] = dict(DEFAULT_WEIGHTS)


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _reset_weights() -> None:
    """Reset weights to defaults. Used by tests."""
    _weights.clear()
    _weights.update(DEFAULT_WEIGHTS)


def _get_scoring_weights() -> str:
    """Return current scoring weights as markdown.

    Returns:
        Markdown-formatted weight table.
    """
    lines = ["# Scoring Weights", ""]
    for dim, w in _weights.items():
        lines.append(f"- **{dim}**: {w:.2f}")
    lines.append(f"\nSum: {sum(_weights.values()):.2f}")
    return "\n".join(lines)


def _set_scoring_weights(
    risk: float,
    usage: float,
    complexity: float,
    testability: float,
    roi: float,
) -> str:
    """Set custom scoring weights. Must sum to ~1.0.

    Args:
        risk: Weight for risk dimension.
        usage: Weight for usage dimension.
        complexity: Weight for complexity dimension.
        testability: Weight for testability dimension.
        roi: Weight for ROI dimension.

    Returns:
        Confirmation or error if weights don't sum to 1.0.
    """
    total = risk + usage + complexity + testability + roi
    if abs(total - 1.0) > 0.01:
        return f"Error: weights sum to {total:.2f}, must sum to 1.0."

    _weights["risk"] = risk
    _weights["usage"] = usage
    _weights["complexity"] = complexity
    _weights["testability"] = testability
    _weights["roi"] = roi
    return f"Scoring weights updated. Sum: {total:.2f}"


def _compute_score(risk: int, usage: int, complexity: int, testability: int, roi: int) -> float:
    """Compute priority score from dimension values and current weights.

    Each dimension is 1-5. Result is 1.0-5.0 when weights sum to 1.0.

    Args:
        risk: Risk score 1-5.
        usage: Usage/frequency score 1-5.
        complexity: Code complexity score 1-5.
        testability: Ease of testing score 1-5.
        roi: Return on investment score 1-5.

    Returns:
        Weighted priority score.
    """
    return (
        _weights["risk"] * risk
        + _weights["usage"] * usage
        + _weights["complexity"] * complexity
        + _weights["testability"] * testability
        + _weights["roi"] * roi
    )


def _score_all_findings() -> str:
    """Apply priority scoring to all findings.

    Updates priority_score on each Finding and returns a sorted summary.

    Returns:
        Markdown-formatted list of findings sorted by priority (highest first).
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "No findings to score."

    for f in _findings.values():
        f.priority_score = _compute_score(f.risk, f.usage, f.complexity, f.testability, f.roi)

    sorted_findings = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)

    lines = [f"# Scored Findings ({len(sorted_findings)})", ""]
    for f in sorted_findings:
        tier = "NOW" if f.priority_score >= 4.0 else "NEXT" if f.priority_score >= 2.5 else "LATER"
        lines.append(f"- **{f.id}** [{tier}] {f.title} (score: {f.priority_score:.1f})")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register scoring engine tools with the MCP server.

    Args:
        mcp: The FastMCP server instance.
    """

    @mcp.tool()
    async def score_all_findings(ctx: Context) -> str:
        """Apply priority scoring formula to all findings.

        Computes priority_score = weighted sum of risk, usage, complexity,
        testability, and ROI. Returns findings sorted by priority with
        tier labels (NOW >= 4.0, NEXT >= 2.5, LATER < 2.5).
        """
        return _score_all_findings()

    @mcp.tool()
    async def get_scoring_weights(ctx: Context) -> str:
        """Get the current scoring weights for the priority formula.

        Shows the weight for each dimension (risk, usage, complexity,
        testability, roi) and their sum.
        """
        return _get_scoring_weights()

    @mcp.tool()
    async def set_scoring_weights(
        ctx: Context,
        risk: float,
        usage: float,
        complexity: float,
        testability: float,
        roi: float,
    ) -> str:
        """Set custom scoring weights. All five weights must sum to 1.0.

        Adjust these to tune priorities for your project. For example,
        increase risk weight for security-critical codebases.
        """
        return _set_scoring_weights(risk, usage, complexity, testability, roi)
