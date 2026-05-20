"""Tests for run trend tracking (multi-run comparison).

Covers: loading multiple runs, trend report generation, velocity metrics.
"""

import json
from pathlib import Path

from lacuna_mcp_server.tools import diff_between_runs as diff_mod
from lacuna_mcp_server.tools.diff_between_runs import (
    _get_trend_report,
    _load_run_history,
)

# ──────────────────────────────────────────────
# Sample run data
# ──────────────────────────────────────────────

RUN_1 = [
    {"title": "No test for auth.py", "gap_type": "missing", "priority_score": 4.0},
    {"title": "No test for db.py", "gap_type": "missing", "priority_score": 3.5},
    {"title": "Low coverage: api.py", "gap_type": "weak", "priority_score": 2.0},
]

RUN_2 = [
    {"title": "No test for auth.py", "gap_type": "missing", "priority_score": 4.0},
    {"title": "Low coverage: api.py", "gap_type": "weak", "priority_score": 2.5},
    {"title": "Flaky: test_payment", "gap_type": "brittle", "priority_score": 3.0},
]

RUN_3 = [
    {"title": "Low coverage: api.py", "gap_type": "weak", "priority_score": 2.5},
    {"title": "Flaky: test_payment", "gap_type": "brittle", "priority_score": 3.0},
]


# ──────────────────────────────────────────────
# Load run history
# ──────────────────────────────────────────────


class TestLoadRunHistory:
    """Test _load_run_history."""

    def test_load_single_file(self, tmp_path: Path) -> None:
        """Should load a single findings file into history."""
        f1 = tmp_path / "findings_run1.json"
        f1.write_text(json.dumps(RUN_1))
        result = _load_run_history([str(f1)])
        assert "1" in result and "loaded" in result.lower()
        assert len(diff_mod._run_history) == 1

    def test_load_multiple_files(self, tmp_path: Path) -> None:
        """Should load multiple findings files in order."""
        f1 = tmp_path / "findings_20260501.json"
        f1.write_text(json.dumps(RUN_1))
        f2 = tmp_path / "findings_20260508.json"
        f2.write_text(json.dumps(RUN_2))
        f3 = tmp_path / "findings_20260515.json"
        f3.write_text(json.dumps(RUN_3))
        result = _load_run_history([str(f1), str(f2), str(f3)])
        assert "3" in result
        assert len(diff_mod._run_history) == 3

    def test_load_missing_file_skipped(self, tmp_path: Path) -> None:
        """Should skip missing files and load the rest."""
        f1 = tmp_path / "findings_run1.json"
        f1.write_text(json.dumps(RUN_1))
        _load_run_history([str(f1), "/nonexistent.json"])
        assert len(diff_mod._run_history) == 1

    def test_load_empty_list(self) -> None:
        """Should handle empty file list."""
        result = _load_run_history([])
        assert "0" in result or "no" in result.lower()


# ──────────────────────────────────────────────
# Trend report
# ──────────────────────────────────────────────


class TestTrendReport:
    """Test _get_trend_report."""

    def test_trend_shows_finding_count_over_time(self, tmp_path: Path) -> None:
        """Should show how total findings change across runs."""
        f1 = tmp_path / "r1.json"
        f1.write_text(json.dumps(RUN_1))
        f2 = tmp_path / "r2.json"
        f2.write_text(json.dumps(RUN_2))
        f3 = tmp_path / "r3.json"
        f3.write_text(json.dumps(RUN_3))
        _load_run_history([str(f1), str(f2), str(f3)])
        result = _get_trend_report()
        # Should show counts: 3, 3, 2
        assert "3" in result
        assert "2" in result

    def test_trend_shows_velocity(self, tmp_path: Path) -> None:
        """Should indicate whether gaps are increasing or decreasing."""
        f1 = tmp_path / "r1.json"
        f1.write_text(json.dumps(RUN_1))
        f2 = tmp_path / "r2.json"
        f2.write_text(json.dumps(RUN_3))  # fewer findings
        _load_run_history([str(f1), str(f2)])
        result = _get_trend_report()
        # Should indicate improvement (decreasing)
        assert "improv" in result.lower() or "decreas" in result.lower() or "↓" in result

    def test_trend_no_history(self) -> None:
        """Should handle no history gracefully."""
        result = _get_trend_report()
        assert "no" in result.lower() or "history" in result.lower()
