"""Tests for priority modifiers in scoring_engine.

Covers: modifier constants, add/remove modifier tools, modifier application
during scoring, clamping, threshold change to 3.5, and list_priority_modifiers.
"""

import pytest

from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings
from lacuna_mcp_server.tools.scoring_engine import (
    PRIORITY_MODIFIERS,
    TIER_NEXT_THRESHOLD,
    TIER_NOW_THRESHOLD,
    _add_modifier_to_finding,
    _list_priority_modifiers,
    _remove_modifier_from_finding,
    _score_all_findings,
    classify_tier,
)

# ──────────────────────────────────────────────
# Threshold change
# ──────────────────────────────────────────────


class TestThresholdChange:
    """Verify NOW threshold is 3.5 per product direction paper."""

    def test_now_threshold_is_3_5(self) -> None:
        """NOW tier triggers at >= 3.5, not 4.0."""
        assert TIER_NOW_THRESHOLD == 3.5

    def test_next_threshold_unchanged(self) -> None:
        """NEXT tier remains at >= 2.5."""
        assert TIER_NEXT_THRESHOLD == 2.5

    def test_classify_tier_at_3_5(self) -> None:
        """Score of 3.5 should classify as NOW."""
        assert classify_tier(3.5) == "NOW"

    def test_classify_tier_at_3_4(self) -> None:
        """Score of 3.4 should classify as NEXT."""
        assert classify_tier(3.4) == "NEXT"

    def test_classify_tier_at_2_5(self) -> None:
        """Score of 2.5 should classify as NEXT."""
        assert classify_tier(2.5) == "NEXT"

    def test_classify_tier_at_2_4(self) -> None:
        """Score of 2.4 should classify as LATER."""
        assert classify_tier(2.4) == "LATER"


# ──────────────────────────────────────────────
# Modifier constants
# ──────────────────────────────────────────────


class TestModifierConstants:
    """Verify the five defined modifiers exist with correct values."""

    def test_changed_no_cov_modifier(self) -> None:
        assert PRIORITY_MODIFIERS["CHANGED_NO_COV"] == 0.5

    def test_flaky_critical_modifier(self) -> None:
        assert PRIORITY_MODIFIERS["FLAKY_CRITICAL"] == 0.5

    def test_no_ci_artifact_modifier(self) -> None:
        assert PRIORITY_MODIFIERS["NO_CI_ARTIFACT"] == 0.5

    def test_auto_generated_modifier(self) -> None:
        assert PRIORITY_MODIFIERS["AUTO_GENERATED"] == -0.5

    def test_out_of_scope_arch_modifier(self) -> None:
        assert PRIORITY_MODIFIERS["OUT_OF_SCOPE_ARCH"] == -0.5

    def test_exactly_five_modifiers(self) -> None:
        assert len(PRIORITY_MODIFIERS) == 5


# ──────────────────────────────────────────────
# Finding model: modifiers_applied field
# ──────────────────────────────────────────────


class TestFindingModifiersField:
    """Verify Finding model has modifiers_applied field."""

    def test_finding_has_modifiers_applied_field(self) -> None:
        """New findings should have an empty modifiers_applied list."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        f = list(_findings.values())[0]
        assert hasattr(f, "modifiers_applied")
        assert f.modifiers_applied == []

    def test_modifiers_applied_serializes(self) -> None:
        """modifiers_applied should appear in model_dump output."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        f = list(_findings.values())[0]
        f.modifiers_applied = ["CHANGED_NO_COV"]
        data = f.model_dump()
        assert "modifiers_applied" in data
        assert data["modifiers_applied"] == ["CHANGED_NO_COV"]


# ──────────────────────────────────────────────
# Add modifier tool
# ──────────────────────────────────────────────


class TestAddModifier:
    """Test add_modifier_to_finding function."""

    def test_add_valid_modifier(self) -> None:
        """Should append modifier to finding's modifiers_applied list."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        result = _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        assert "added" in result.lower() or "applied" in result.lower()
        assert "CHANGED_NO_COV" in _findings[fid].modifiers_applied

    def test_add_invalid_modifier_rejected(self) -> None:
        """Should reject modifier keys not in PRIORITY_MODIFIERS."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        result = _add_modifier_to_finding(fid, "INVALID_KEY")
        assert "error" in result.lower() or "invalid" in result.lower()

    def test_add_modifier_invalid_finding_id(self) -> None:
        """Should return error for non-existent finding ID."""
        result = _add_modifier_to_finding("TG-999", "CHANGED_NO_COV")
        assert "error" in result.lower() or "not found" in result.lower()

    def test_duplicate_modifier_idempotent(self) -> None:
        """Adding the same modifier twice should not duplicate it."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        assert _findings[fid].modifiers_applied.count("CHANGED_NO_COV") == 1


# ──────────────────────────────────────────────
# Remove modifier tool
# ──────────────────────────────────────────────


class TestRemoveModifier:
    """Test remove_modifier_from_finding function."""

    def test_remove_existing_modifier(self) -> None:
        """Should remove a previously applied modifier."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        result = _remove_modifier_from_finding(fid, "CHANGED_NO_COV")
        assert "removed" in result.lower()
        assert "CHANGED_NO_COV" not in _findings[fid].modifiers_applied

    def test_remove_non_applied_modifier(self) -> None:
        """Should handle removing a modifier that wasn't applied."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        result = _remove_modifier_from_finding(fid, "CHANGED_NO_COV")
        assert "not applied" in result.lower() or "not found" in result.lower()

    def test_remove_invalid_finding_id(self) -> None:
        """Should return error for non-existent finding ID."""
        result = _remove_modifier_from_finding("TG-999", "CHANGED_NO_COV")
        assert "error" in result.lower() or "not found" in result.lower()


# ──────────────────────────────────────────────
# Modifier application during scoring
# ──────────────────────────────────────────────


class TestApplyModifiers:
    """Test _apply_modifiers logic during scoring."""

    def test_positive_modifier_increases_score(self) -> None:
        """A +0.5 modifier should increase the final score."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        _score_all_findings()
        # Base score with risk=3, all others=1 and default weights:
        # 0.30*3 + 0.20*1 + 0.15*1 + 0.15*1 + 0.20*1 = 0.9+0.2+0.15+0.15+0.2 = 1.6
        # With +0.5 modifier: 2.1
        assert _findings[fid].priority_score == pytest.approx(2.1)

    def test_negative_modifier_decreases_score(self) -> None:
        """A -0.5 modifier should decrease the final score."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        _add_modifier_to_finding(fid, "AUTO_GENERATED")
        _score_all_findings()
        # Base 1.6 - 0.5 = 1.1
        assert _findings[fid].priority_score == pytest.approx(1.1)

    def test_multiple_modifiers_stack(self) -> None:
        """Multiple modifiers should be additive."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        fid = list(_findings.keys())[0]
        _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        _add_modifier_to_finding(fid, "FLAKY_CRITICAL")
        _score_all_findings()
        # Base 1.6 + 0.5 + 0.5 = 2.6
        assert _findings[fid].priority_score == pytest.approx(2.6)

    def test_clamp_at_maximum(self) -> None:
        """Score should not exceed 5.0 even with modifiers."""
        _add_finding("unit", "test", "summary", "missing", risk=5)
        fid = list(_findings.keys())[0]
        f = _findings[fid]
        f.usage = 5
        f.complexity = 5
        f.testability = 5
        f.roi = 5
        _add_modifier_to_finding(fid, "CHANGED_NO_COV")
        _score_all_findings()
        # Base 5.0 + 0.5 = 5.5, clamped to 5.0
        assert f.priority_score == 5.0

    def test_clamp_at_minimum(self) -> None:
        """Score should not go below 1.0 even with negative modifiers."""
        _add_finding("unit", "test", "summary", "missing", risk=1)
        fid = list(_findings.keys())[0]
        _add_modifier_to_finding(fid, "AUTO_GENERATED")
        _add_modifier_to_finding(fid, "OUT_OF_SCOPE_ARCH")
        _score_all_findings()
        # Base 1.0 - 0.5 - 0.5 = 0.0, clamped to 1.0
        assert _findings[fid].priority_score == 1.0

    def test_no_modifiers_unchanged(self) -> None:
        """Finding without modifiers should score identically to before."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        fid = list(_findings.keys())[0]
        # Base score: 0.30*3 + 0.20*1 + 0.15*1 + 0.15*1 + 0.20*1 = 1.6
        assert _findings[fid].priority_score == pytest.approx(1.6)


# ──────────────────────────────────────────────
# List priority modifiers tool
# ──────────────────────────────────────────────


class TestListModifiers:
    """Test list_priority_modifiers tool."""

    def test_returns_all_modifiers(self) -> None:
        """Should list all 5 modifiers with their values."""
        result = _list_priority_modifiers()
        assert "CHANGED_NO_COV" in result
        assert "FLAKY_CRITICAL" in result
        assert "NO_CI_ARTIFACT" in result
        assert "AUTO_GENERATED" in result
        assert "OUT_OF_SCOPE_ARCH" in result
        assert "+0.5" in result or "0.5" in result
        assert "-0.5" in result
