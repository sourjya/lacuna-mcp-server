"""Scoring engine for Phase 8 of the audit workflow.

Applies a weighted priority formula to all findings to produce a
priority_score (1.0-5.0) that determines remediation order. After
computing the base score, context-aware modifiers (+/-0.5) are applied
and the result is clamped to [1.0, 5.0].

Architecture role:
    Sits between gap detection (Phase 5) and remediation planning (Phase 8).
    Reads findings from gap_detector (cross-module dependency via deferred import),
    computes a weighted score for each, applies modifiers, and writes the result
    back onto the Finding object's priority_score field. The remediation_planner
    then reads these scores to build tiered plans.

Formula:
    base = w_risk * risk + w_usage * usage + w_complexity * complexity
         + w_testability * testability + w_roi * roi
    final = clamp(base + sum(applicable_modifiers), 1.0, 5.0)

    Each dimension is an integer 1-5. Weights must sum to 1.0, so the base
    range is 1.0-5.0. Modifiers can push it outside that range, hence clamping.

Key design decisions:
    - Weights are module-level mutable state rather than per-call parameters
      because the LLM adjusts them once and then scores all findings.
    - The 1% tolerance on weight sum (abs(total - 1.0) > 0.01) accommodates
      floating-point rounding without being so loose that bad inputs slip through.
    - Tier thresholds (NOW >= 3.5, NEXT >= 2.5, LATER < 2.5) are defined here
      as the single source of truth used by remediation_planner and exporter.
    - Modifiers are LLM-applied tags on findings (via add_modifier_to_finding)
      that adjust priority based on contextual signals the LLM observes
      (git diff, CI config, code patterns). They are additive and idempotent.

See also: docs/architecture/master-spec.md section 8
See also: models/finding_models.py for the Finding model with dimension fields.
See also: remediation_planner.py which consumes the scored findings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

if TYPE_CHECKING:
    from lacuna_mcp_server.models.finding_models import Finding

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

TIER_NOW_THRESHOLD: float = 3.5
TIER_NEXT_THRESHOLD: float = 2.5

# ──────────────────────────────────────────────
# Priority modifiers - context-aware score adjustments
# Applied after base score, before tier classification.
# Positive values boost priority; negative values reduce it.
# ──────────────────────────────────────────────

PRIORITY_MODIFIERS: dict[str, float] = {
    "CHANGED_NO_COV": +0.5,  # Changed code in current diff with no test coverage
    "FLAKY_CRITICAL": +0.5,  # Associated with a flaky or quarantined test
    "NO_CI_ARTIFACT": +0.5,  # No CI artifact exists for debugging this area
    "AUTO_GENERATED": -0.5,  # Auto-generated, low-risk code
    "OUT_OF_SCOPE_ARCH": -0.5,  # Requires architecture work outside audit scope
}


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


def _apply_modifiers(finding: "Finding") -> float:
    """Compute the total modifier adjustment for a finding.

    Sums the values of all modifiers in finding.modifiers_applied.
    Only valid modifier keys (present in PRIORITY_MODIFIERS) are counted.

    Args:
        finding: The Finding object with modifiers_applied populated.

    Returns:
        Total adjustment value (can be positive or negative).
    """
    # Import here to avoid circular - Finding type used for annotation only
    total = 0.0
    for mod in finding.modifiers_applied:
        if mod in PRIORITY_MODIFIERS:
            total += PRIORITY_MODIFIERS[mod]
    return total


def _add_modifier_to_finding(finding_id: str, modifier: str) -> str:
    """Add a priority modifier to a finding.

    Validates the modifier key against PRIORITY_MODIFIERS and the finding ID
    against existing findings. Idempotent - adding the same modifier twice
    has no additional effect.

    Args:
        finding_id: ID of the finding (e.g., 'TG-001').
        modifier: Modifier key (must be in PRIORITY_MODIFIERS).

    Returns:
        Confirmation or error message.

    Side effects:
        Appends modifier to finding.modifiers_applied if valid and not duplicate.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if modifier not in PRIORITY_MODIFIERS:
        valid = ", ".join(PRIORITY_MODIFIERS.keys())
        return f"Error: invalid modifier '{modifier}'. Valid modifiers: {valid}"

    if finding_id not in _findings:
        return f"Error: finding '{finding_id}' not found."

    f = _findings[finding_id]
    if modifier not in f.modifiers_applied:
        f.modifiers_applied.append(modifier)

    value = PRIORITY_MODIFIERS[modifier]
    sign = "+" if value > 0 else ""
    return f"Applied modifier {modifier} ({sign}{value}) to {finding_id}."


def _remove_modifier_from_finding(finding_id: str, modifier: str) -> str:
    """Remove a priority modifier from a finding.

    Args:
        finding_id: ID of the finding (e.g., 'TG-001').
        modifier: Modifier key to remove.

    Returns:
        Confirmation or error message.

    Side effects:
        Removes modifier from finding.modifiers_applied if present.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if finding_id not in _findings:
        return f"Error: finding '{finding_id}' not found."

    f = _findings[finding_id]
    if modifier not in f.modifiers_applied:
        return f"Modifier '{modifier}' not applied to {finding_id}."

    f.modifiers_applied.remove(modifier)
    return f"Removed modifier {modifier} from {finding_id}."


def _list_priority_modifiers() -> str:
    """Return all available priority modifiers and their values.

    Returns:
        Markdown-formatted table of modifier keys, values, and descriptions.
    """
    lines = ["# Priority Modifiers", "", "| Modifier | Value | Description |", "|----------|-------|-------------|"]
    descriptions = {
        "CHANGED_NO_COV": "Changed code with no test coverage",
        "FLAKY_CRITICAL": "Associated with flaky/quarantined test",
        "NO_CI_ARTIFACT": "No CI artifact for debugging this area",
        "AUTO_GENERATED": "Auto-generated, low-risk code",
        "OUT_OF_SCOPE_ARCH": "Requires architecture work outside audit scope",
    }
    for key, value in PRIORITY_MODIFIERS.items():
        sign = "+" if value > 0 else ""
        desc = descriptions.get(key, "")
        lines.append(f"| {key} | {sign}{value} | {desc} |")
    return "\n".join(lines)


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
        base = _compute_score(f.risk, f.usage, f.complexity, f.testability, f.roi)
        # Apply context-aware modifiers and clamp to valid range [1.0, 5.0]
        modifier_total = _apply_modifiers(f)
        f.priority_score = max(1.0, min(5.0, base + modifier_total))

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
        testability, and ROI. Applies context-aware modifiers. Returns findings
        sorted by priority with tier labels (NOW >= 3.5, NEXT >= 2.5, LATER < 2.5).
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

    @mcp.tool()
    async def add_modifier_to_finding(
        ctx: Context,
        finding_id: str,
        modifier: str,
    ) -> str:
        """Add a priority modifier to a finding before scoring.

        Modifiers adjust the base score by +/-0.5. Use after analyzing
        context (git diff, CI config, code patterns) to boost or reduce
        priority. Idempotent - adding the same modifier twice is a no-op.
        """
        return _add_modifier_to_finding(finding_id, modifier)

    @mcp.tool()
    async def remove_modifier_from_finding(
        ctx: Context,
        finding_id: str,
        modifier: str,
    ) -> str:
        """Remove a previously applied priority modifier from a finding.

        Use to correct a mistakenly applied modifier before scoring.
        """
        return _remove_modifier_from_finding(finding_id, modifier)

    @mcp.tool()
    async def list_priority_modifiers(ctx: Context) -> str:
        """List all available priority modifiers and their score adjustments.

        Shows modifier keys, values (+/-0.5), and descriptions.
        Use this to decide which modifiers to apply to findings.
        """
        return _list_priority_modifiers()
