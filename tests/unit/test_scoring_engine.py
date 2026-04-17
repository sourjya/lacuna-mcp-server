"""Tests for lacuna_mcp_server.tools.scoring_engine.

Covers the priority scoring formula, weight management, and
score_all_findings application to existing findings.
"""

import pytest

from lacuna_mcp_server.tools.gap_detector import _add_finding, _clear_findings, _findings
from lacuna_mcp_server.tools.scoring_engine import (
    DEFAULT_WEIGHTS,
    _get_scoring_weights,
    _reset_weights,
    _score_all_findings,
    _set_scoring_weights,
)


@pytest.fixture(autouse=True)
def _reset():
    _clear_findings()
    _reset_weights()
    yield
    _clear_findings()
    _reset_weights()


# ──────────────────────────────────────────────
# Weights
# ──────────────────────────────────────────────


class TestWeights:
    def test_default_weights_sum_to_one(self) -> None:
        """Weights must sum to 1.0 for the formula to produce 1-5 range scores."""
        assert abs(sum(DEFAULT_WEIGHTS.values()) - 1.0) < 0.001

    def test_get_scoring_weights(self) -> None:
        result = _get_scoring_weights()
        assert isinstance(result, str)
        assert "risk" in result.lower()

    def test_set_scoring_weights(self) -> None:
        result = _set_scoring_weights(risk=0.5, usage=0.1, complexity=0.1, testability=0.1, roi=0.2)
        assert isinstance(result, str)
        # Verify they took effect
        weights_str = _get_scoring_weights()
        assert "0.5" in weights_str or "50" in weights_str

    def test_set_weights_rejects_bad_sum(self) -> None:
        """Weights that don't sum to ~1.0 should be rejected."""
        result = _set_scoring_weights(risk=0.9, usage=0.9, complexity=0.9, testability=0.9, roi=0.9)
        assert "error" in result.lower() or "sum" in result.lower()


# ──────────────────────────────────────────────
# Scoring
# ──────────────────────────────────────────────


class TestScoring:
    def test_scores_findings(self) -> None:
        """Should compute priority_score on all findings."""
        _add_finding("unit", "t1", "s1", "missing", risk=4)
        _add_finding("unit", "t2", "s2", "weak", risk=2)
        result = _score_all_findings()
        assert isinstance(result, str)
        # All findings should have non-zero scores
        for f in _findings.values():
            assert f.priority_score > 0

    def test_higher_risk_gets_higher_score(self) -> None:
        """A finding with higher risk should score higher (all else equal)."""
        _add_finding("unit", "high", "s", "missing", risk=5)
        _add_finding("unit", "low", "s", "missing", risk=1)
        _score_all_findings()
        scores = {f.title: f.priority_score for f in _findings.values()}
        assert scores["high"] > scores["low"]

    def test_returns_sorted_results(self) -> None:
        """Result should list findings sorted by priority (highest first)."""
        _add_finding("unit", "low", "s", "missing", risk=1)
        _add_finding("unit", "high", "s", "missing", risk=5)
        result = _score_all_findings()
        # "high" should appear before "low" in the output
        high_pos = result.find("high")
        low_pos = result.find("low")
        assert high_pos < low_pos

    def test_empty_findings(self) -> None:
        """Should handle no findings gracefully."""
        result = _score_all_findings()
        assert isinstance(result, str)

    def test_formula_produces_expected_range(self) -> None:
        """With all dimensions at 5, score should be 5.0."""
        _add_finding("unit", "max", "s", "missing", risk=5)
        f = list(_findings.values())[0]
        f.usage = 5
        f.complexity = 5
        f.testability = 5
        f.roi = 5
        _score_all_findings()
        assert f.priority_score == pytest.approx(5.0)

    def test_formula_minimum(self) -> None:
        """With all dimensions at 1, score should be 1.0."""
        _add_finding("unit", "min", "s", "missing", risk=1)
        _score_all_findings()
        f = list(_findings.values())[0]
        assert f.priority_score == pytest.approx(1.0)
