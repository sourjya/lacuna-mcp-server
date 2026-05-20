"""Tests for flakiness fix guidance tool.

Covers: root-cause-specific remediation advice.
"""

from lacuna_mcp_server.tools.deep_checks import _get_flakiness_fix_guidance


class TestFlakinessFixes:
    """Test _get_flakiness_fix_guidance."""

    def test_timing_guidance(self) -> None:
        """Should provide timing-specific fixes for sleep-based flakiness."""
        result = _get_flakiness_fix_guidance("timing")
        assert "poll" in result.lower() or "wait" in result.lower()

    def test_concurrency_guidance(self) -> None:
        """Should provide concurrency-specific fixes."""
        result = _get_flakiness_fix_guidance("concurrency")
        assert "lock" in result.lower() or "isolat" in result.lower()

    def test_shared_state_guidance(self) -> None:
        """Should provide shared state fixes."""
        result = _get_flakiness_fix_guidance("shared_state")
        assert "fixture" in result.lower() or "isolat" in result.lower()

    def test_network_guidance(self) -> None:
        """Should provide network-specific fixes."""
        result = _get_flakiness_fix_guidance("network")
        assert "mock" in result.lower() or "stub" in result.lower()

    def test_ordering_guidance(self) -> None:
        """Should provide test ordering fixes."""
        result = _get_flakiness_fix_guidance("ordering")
        assert "independent" in result.lower() or "isolat" in result.lower()

    def test_all_categories(self) -> None:
        """Should return all categories when no specific one given."""
        result = _get_flakiness_fix_guidance()
        assert "timing" in result.lower()
        assert "concurrency" in result.lower()
        assert "network" in result.lower()

    def test_unknown_category(self) -> None:
        """Should handle unknown category gracefully."""
        result = _get_flakiness_fix_guidance("unknown_category")
        assert "not recognized" in result.lower() or "unknown" in result.lower()
