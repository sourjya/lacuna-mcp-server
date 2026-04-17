"""Tests for lacuna_mcp_server.tools.step_orchestrator.

Covers PHASES dict, phase guidance generation, completion auto-detection,
phase advancement, and progress reporting. Tests call underscore-prefixed
functions directly for isolation.
"""

import pytest

from lacuna_mcp_server.tools.step_orchestrator import (
    PHASES,
    _advance_phase,
    _follow_audit_plan,
    _get_audit_progress,
    _get_current_phase_status,
    _get_phase_guidance,
    _reset_orchestrator,
)

# ──────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset():
    """Reset orchestrator state before each test."""
    _reset_orchestrator()
    yield
    _reset_orchestrator()


# ──────────────────────────────────────────────
# PHASES dict
# ──────────────────────────────────────────────


class TestPhases:
    """Tests for the PHASES constant."""

    def test_has_eight_phases(self) -> None:
        """Master spec defines exactly 8 audit phases."""
        assert len(PHASES) == 8

    def test_phases_are_numbered_1_through_8(self) -> None:
        """Phase keys should be integers 1-8."""
        assert set(PHASES.keys()) == {1, 2, 3, 4, 5, 6, 7, 8}

    def test_phase_1_is_project_context(self) -> None:
        """Phase 1 should be about project context."""
        assert "context" in PHASES[1].lower() or "project" in PHASES[1].lower()

    def test_phase_8_is_output(self) -> None:
        """Phase 8 should be about scoring/output/remediation."""
        assert "scoring" in PHASES[8].lower() or "output" in PHASES[8].lower() or "remediation" in PHASES[8].lower()


# ──────────────────────────────────────────────
# Phase guidance
# ──────────────────────────────────────────────


class TestPhaseGuidance:
    """Tests for _get_phase_guidance()."""

    def test_returns_markdown(self) -> None:
        """Should return markdown with headers."""
        result = _get_phase_guidance(1)
        assert isinstance(result, str)
        assert "#" in result

    def test_includes_objective(self) -> None:
        """Guidance should include an objective section."""
        result = _get_phase_guidance(1)
        assert "objective" in result.lower()

    def test_includes_tools_to_use(self) -> None:
        """Guidance should list which tools to call."""
        result = _get_phase_guidance(1)
        assert "tool" in result.lower()

    def test_includes_expected_outputs(self) -> None:
        """Guidance should describe what should exist when done."""
        result = _get_phase_guidance(1)
        assert "output" in result.lower() or "expected" in result.lower()

    def test_all_phases_have_guidance(self) -> None:
        """Every phase 1-8 should return non-empty guidance."""
        for phase_num in range(1, 9):
            result = _get_phase_guidance(phase_num)
            assert len(result) > 50, f"Phase {phase_num} guidance too short"

    def test_unknown_phase_returns_fallback(self) -> None:
        """Phase numbers outside 1-8 should return a fallback message."""
        result = _get_phase_guidance(99)
        assert isinstance(result, str)
        assert "unknown" in result.lower() or "invalid" in result.lower()


# ──────────────────────────────────────────────
# Phase completion detection
# ──────────────────────────────────────────────


class TestPhaseCompletion:
    """Tests for completion auto-detection via get_current_phase_status."""

    def test_starts_at_phase_1(self) -> None:
        """Fresh orchestrator should be on phase 1."""
        status = _get_current_phase_status()
        assert status["current_phase"] == 1

    def test_phase_1_complete_when_context_set(self) -> None:
        """Phase 1 should show completion when project context has data."""
        from lacuna_mcp_server.tools.project_context import (
            _clear_project_context,
            _set_project_context,
        )

        _set_project_context(description="Test", languages=["Python"])
        status = _get_current_phase_status()
        assert status["completion"][1] > 0
        _clear_project_context()

    def test_returns_completion_for_all_phases(self) -> None:
        """Status should include completion percentages for all 8 phases."""
        status = _get_current_phase_status()
        assert "completion" in status
        assert len(status["completion"]) == 8


# ──────────────────────────────────────────────
# Phase advancement
# ──────────────────────────────────────────────


class TestAdvancePhase:
    """Tests for _advance_phase()."""

    def test_advances_to_next_phase(self) -> None:
        """Should move current_phase forward by 1."""
        result = _advance_phase()
        assert isinstance(result, str)
        status = _get_current_phase_status()
        assert status["current_phase"] == 2

    def test_cannot_advance_past_phase_8(self) -> None:
        """Should not go beyond phase 8."""
        for _ in range(10):
            _advance_phase()
        status = _get_current_phase_status()
        assert status["current_phase"] == 8

    def test_advance_returns_next_guidance(self) -> None:
        """Should include guidance for the new phase in the response."""
        result = _advance_phase()
        # Should mention phase 2 content
        assert "phase" in result.lower()


# ──────────────────────────────────────────────
# follow_audit_plan
# ──────────────────────────────────────────────


class TestFollowAuditPlan:
    """Tests for _follow_audit_plan()."""

    def test_returns_current_phase_guidance(self) -> None:
        """With no argument, should return guidance for current phase."""
        result = _follow_audit_plan()
        assert isinstance(result, str)
        assert len(result) > 50

    def test_returns_specific_phase_guidance(self) -> None:
        """With a phase number, should return that phase's guidance."""
        result = _follow_audit_plan(phase=3)
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# get_audit_progress
# ──────────────────────────────────────────────


class TestGetAuditProgress:
    """Tests for _get_audit_progress()."""

    def test_returns_markdown(self) -> None:
        """Should return a markdown progress report."""
        result = _get_audit_progress()
        assert isinstance(result, str)
        assert "#" in result

    def test_lists_all_phases(self) -> None:
        """Should mention all 8 phases."""
        result = _get_audit_progress()
        for phase_name in PHASES.values():
            assert phase_name in result

    def test_shows_current_phase_indicator(self) -> None:
        """Should visually indicate which phase is current."""
        result = _get_audit_progress()
        # Should have some kind of indicator for current phase
        assert "1" in result  # At minimum, phase 1 should be referenced
