"""Tests for lacuna_mcp_server.utils.state_collector.

Covers get_state_summary() which aggregates state from all tool modules
to support phase completion auto-detection. Uses lazy imports to avoid
circular dependencies.
"""

from lacuna_mcp_server.utils.state_collector import get_state_summary

# ──────────────────────────────────────────────
# get_state_summary
# ──────────────────────────────────────────────


class TestGetStateSummary:
    """Tests for get_state_summary() - aggregates state for progress detection."""

    def test_returns_dict(self) -> None:
        """Should return a dictionary."""
        result = get_state_summary()
        assert isinstance(result, dict)

    def test_has_project_context_key(self) -> None:
        """Should include project context state."""
        result = get_state_summary()
        assert "project_context" in result

    def test_project_context_reflects_state(self) -> None:
        """Should reflect actual project context when fields are set."""
        from lacuna_mcp_server.tools.project_context import (
            _clear_project_context,
            _set_project_context,
        )

        _clear_project_context()
        summary = get_state_summary()
        assert summary["project_context"]["has_description"] is False

        _set_project_context(description="Test project", languages=["Python"])
        summary = get_state_summary()
        assert summary["project_context"]["has_description"] is True
        assert summary["project_context"]["language_count"] == 1

        _clear_project_context()

    def test_has_all_phase_keys(self) -> None:
        """Should have keys for all 8 phases' data sources.

        Even phases not yet implemented should have placeholder keys
        so the orchestrator can check them without errors.
        """
        result = get_state_summary()
        expected_keys = [
            "project_context",
            "inventory",
            "coverage",
            "findings",
            "deep_checks",
            "ci_findings",
            "remediation",
        ]
        for key in expected_keys:
            assert key in result, f"Missing key: {key}"

    def test_unimplemented_phases_have_zero_counts(self) -> None:
        """Phases not yet built should report zero counts."""
        result = get_state_summary()
        assert result["inventory"]["source_count"] == 0
        assert result["inventory"]["test_count"] == 0
        assert result["findings"]["count"] == 0
