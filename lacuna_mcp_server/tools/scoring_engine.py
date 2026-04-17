"""Scoring engine for Phase 8 of the audit workflow.

Applies a weighted priority formula to all findings to produce a
priority_score (1.0-5.0) that determines remediation order.

Architecture role:
    Sits between gap detection (Phase 5) and remediation planning (Phase 8).
    Reads findings from gap_detector (cross-module dependency via deferred import),
    computes a weighted score for each, and writes the result back onto the Finding
    object's priority_score field. The remediation_planner then reads these scores
    to build tiered plans.

Formula:
    priority_score = w_risk * risk + w_usage * usage + w_complexity * complexity
                   + w_testability * testability + w_roi * roi

    Each dimension is an integer 1-5. Weights must sum to 1.0, so the output
    range is 1.0-5.0 when all constraints are satisfied.

Key design decisions:
    - Weights are module-level mutable state rather than per-call parameters
      because the LLM adjusts them once and then scores all findings. This avoids
      passing weights through every tool call.
    - The 1% tolerance on weight sum (abs(total - 1.0) > 0.01) accommodates
      floating-point rounding without being so loose that bad inputs slip through.
    - Tier thresholds (NOW >= 4.0, NEXT >= 2.5, LATER < 2.5) are defined here
      for display and must stay in sync with remediation_planner.py.

See also: docs/architecture/master-spec.md section 8
See also: models/finding_models.py for the Finding model with dimension fields.
See also: remediation_planner.py which consumes the scored findings.
"""

from __future__ import annotations

from mcp.server.fastmcp import Context, FastMCP

# ──────────────────────────────────────────────
# Default weights - must sum to 1.0
# ──────────────────────────────────────────────

# Canonical default weights for the priority formula. Each key corresponds
# to a scoring dimension on the Finding model. Values were chosen to
# emphasize risk and ROI while giving moderate weight to usage patterns.
# These are copied into _weights at module load and on reset.
DEFAULT_WEIGHTS: dict[str, float] = {
    "risk": 0.30,
    "usage": 0.20,
    "complexity": 0.15,
    "testability": 0.15,
    "roi": 0.20,
}

# Mutable working copy of weights. The LLM can adjust these via
# set_scoring_weights without affecting DEFAULT_WEIGHTS.
# Invariant: values must sum to 1.0 (enforced by _set_scoring_weights).
_weights: dict[str, float] = dict(DEFAULT_WEIGHTS)

# ──────────────────────────────────────────────
# Tier thresholds - single source of truth
# Used by scoring_engine, remediation_planner, comprehensive_exporter.
# ──────────────────────────────────────────────

TIER_NOW_THRESHOLD: float = 4.0
TIER_NEXT_THRESHOLD: float = 2.5


def classify_tier(score: float) -> str:
    """Classify a priority score into NOW/NEXT/LATER tier.

    Args:
        score: Priority score (1.0-5.0).

    Returns:
        Tier label string.
    """
    if score >= TIER_NOW_THRESHOLD:
        return "NOW"
    if score >= TIER_NEXT_THRESHOLD:
        return "NEXT"
    return "LATER"


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _reset_weights() -> None:
    """Reset weights to defaults.

    Justification:
        Needed by tests to restore deterministic state between test cases,
        and by any future "clear all" operation.

    Side effects:
        Replaces all entries in module-level _weights with DEFAULT_WEIGHTS values.
    """
    _weights.clear()
    _weights.update(DEFAULT_WEIGHTS)


def _get_scoring_weights() -> str:
    """Return current scoring weights as markdown.

    Justification:
        Allows the LLM and user to inspect weights before scoring,
        so they can decide whether to adjust them for the target project.

    Returns:
        Markdown-formatted table of dimension weights and their sum.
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
    """Set custom scoring weights. Must sum to ~1.0 (within 0.01 tolerance).

    Justification:
        Different projects have different priorities. A security-critical
        codebase should weight risk higher; a high-traffic service should
        weight usage higher. This lets the auditor tune the formula.

    Args:
        risk: Weight for risk dimension (0.0-1.0).
        usage: Weight for usage/frequency dimension (0.0-1.0).
        complexity: Weight for code complexity dimension (0.0-1.0).
        testability: Weight for ease-of-testing dimension (0.0-1.0).
        roi: Weight for return-on-investment dimension (0.0-1.0).

    Returns:
        Confirmation string with the new sum, or an error message if
        weights do not sum to 1.0 within tolerance.

    Side effects:
        Mutates module-level _weights dict on success.
    """
    total = risk + usage + complexity + testability + roi
    # 1% tolerance for floating-point rounding (e.g., 0.30 + 0.20 + ... != exactly 1.0)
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

    Each dimension is an integer 1-5. The result is a float in [1.0, 5.0]
    when weights sum to 1.0 (guaranteed by _set_scoring_weights validation).

    Justification:
        Extracted as a pure function so it can be unit-tested independently
        of the Finding model and gap_detector state.

    Args:
        risk: Risk score 1-5 (higher = more risky code).
        usage: Usage/frequency score 1-5 (higher = more frequently executed).
        complexity: Code complexity score 1-5 (higher = more complex).
        testability: Ease of testing score 1-5 (higher = easier to test).
        roi: Return on investment score 1-5 (higher = more value from testing).

    Returns:
        Weighted priority score as a float.
    """
    return (
        _weights["risk"] * risk
        + _weights["usage"] * usage
        + _weights["complexity"] * complexity
        + _weights["testability"] * testability
        + _weights["roi"] * roi
    )


def _score_all_findings() -> str:
    """Apply priority scoring to all findings and return a sorted summary.

    Iterates over all findings in gap_detector._findings, computes
    priority_score using the current weights, writes it back onto each
    Finding object, then returns a sorted markdown summary with tier labels.

    Justification:
        Batch scoring ensures all findings are comparable under the same
        weight configuration. Mutating Finding.priority_score in place
        avoids duplicating finding data across modules.

    Returns:
        Markdown-formatted list of findings sorted by priority (highest first),
        each labeled with its tier (NOW/NEXT/LATER).

    Side effects:
        Mutates priority_score on every Finding in gap_detector._findings.
    """
    # Deferred import to avoid circular dependency with gap_detector.
    # gap_detector owns _findings; we read and mutate priority_score here.
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _findings:
        return "No findings to score."

    for f in _findings.values():
        f.priority_score = _compute_score(f.risk, f.usage, f.complexity, f.testability, f.roi)

    sorted_findings = sorted(_findings.values(), key=lambda f: f.priority_score, reverse=True)

    lines = [f"# Scored Findings ({len(sorted_findings)})", ""]
    for f in sorted_findings:
        # Tier thresholds must stay in sync with remediation_planner.py
        tier = classify_tier(f.priority_score)
        lines.append(f"- **{f.id}** [{tier}] {f.title} (score: {f.priority_score:.1f})")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register scoring engine tools with the MCP server.

    Exposes three tools: score all findings, get weights, set weights.
    These are used in Phase 8 before remediation planning.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 3 tool handlers on the provided MCP server.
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
