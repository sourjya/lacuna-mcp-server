"""Tests for per-test dynamic coverage context (spec-23).

Covers: ingestion of coverage.py JSON with show_contexts, reverse index
building, query tools, incidental coverage detection, instructions tool.
"""

import json
from pathlib import Path

from lacuna_mcp_server.tools.coverage_analyzer import (
    _file_to_tests,
    _get_per_test_coverage_instructions,
    _get_tests_covering_file,
    _ingest_per_test_coverage,
    _list_incidentally_covered_files,
    _per_test_data,
)

# ──────────────────────────────────────────────
# Sample coverage.py JSON with show_contexts=true
# ──────────────────────────────────────────────

SAMPLE_COVERAGE_JSON = {
    "meta": {"version": "7.5.0", "show_contexts": True},
    "files": {
        "src/auth.py": {
            "executed_lines": [1, 2, 3, 10, 11],
            "contexts": {
                "1": ["tests/test_auth.py::test_login|run"],
                "2": ["tests/test_auth.py::test_login|run"],
                "3": ["tests/test_auth.py::test_login|run", "tests/test_auth.py::test_logout|run"],
                "10": ["tests/test_auth.py::test_logout|run"],
                "11": ["tests/test_auth.py::test_logout|run"],
            },
        },
        "src/db.py": {
            "executed_lines": [5, 6],
            "contexts": {
                "5": ["tests/test_auth.py::test_login|run"],
                "6": ["tests/test_auth.py::test_login|run"],
            },
        },
    },
}


# ──────────────────────────────────────────────
# Ingestion
# ──────────────────────────────────────────────


class TestIngestion:
    """Test _ingest_per_test_coverage."""

    def test_ingest_valid_json(self, tmp_path: Path) -> None:
        """Should parse coverage.py JSON and populate per-test data."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE_JSON))
        result = _ingest_per_test_coverage(str(report))
        assert "ingested" in result.lower() or "parsed" in result.lower()
        assert len(_per_test_data) > 0

    def test_builds_reverse_index(self, tmp_path: Path) -> None:
        """Should build file_to_tests reverse index."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE_JSON))
        _ingest_per_test_coverage(str(report))
        assert "src/auth.py" in _file_to_tests
        assert "tests/test_auth.py::test_login" in _file_to_tests["src/auth.py"]
        assert "tests/test_auth.py::test_logout" in _file_to_tests["src/auth.py"]

    def test_ingest_missing_file(self) -> None:
        """Should handle missing file gracefully."""
        result = _ingest_per_test_coverage("/nonexistent/coverage.json")
        assert "error" in result.lower() or "not found" in result.lower()

    def test_ingest_no_contexts(self, tmp_path: Path) -> None:
        """Should handle JSON without show_contexts data."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps({"files": {"src/a.py": {"executed_lines": [1]}}}))
        _ingest_per_test_coverage(str(report))
        # Should succeed but with no per-test data
        assert len(_per_test_data) == 0


# ──────────────────────────────────────────────
# Query tools
# ──────────────────────────────────────────────


class TestGetTestsCoveringFile:
    """Test _get_tests_covering_file."""

    def test_returns_covering_tests(self, tmp_path: Path) -> None:
        """Should return test functions that cover a file."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE_JSON))
        _ingest_per_test_coverage(str(report))
        result = _get_tests_covering_file("src/auth.py")
        assert "test_login" in result
        assert "test_logout" in result

    def test_returns_empty_for_unknown_file(self, tmp_path: Path) -> None:
        """Should handle unknown file gracefully."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE_JSON))
        _ingest_per_test_coverage(str(report))
        result = _get_tests_covering_file("src/unknown.py")
        assert "no" in result.lower() or "none" in result.lower()

    def test_no_data_loaded(self) -> None:
        """Should indicate no per-test data when none loaded."""
        result = _get_tests_covering_file("src/auth.py")
        assert "no per-test" in result.lower() or "not loaded" in result.lower()


# ──────────────────────────────────────────────
# Incidental coverage
# ──────────────────────────────────────────────


class TestIncidentalCoverage:
    """Test _list_incidentally_covered_files."""

    def test_detects_incidental_coverage(self, tmp_path: Path) -> None:
        """Files covered only by tests that don't target them are incidental."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE_JSON))
        _ingest_per_test_coverage(str(report))
        # src/db.py is covered by test_auth tests - incidental if no test_db exists
        result = _list_incidentally_covered_files()
        # db.py is covered by auth tests, which don't target it by name
        assert "db.py" in result

    def test_no_data_loaded(self) -> None:
        """Should indicate no data when none loaded."""
        result = _list_incidentally_covered_files()
        assert "no per-test" in result.lower() or "not loaded" in result.lower()


# ──────────────────────────────────────────────
# Instructions tool
# ──────────────────────────────────────────────


class TestInstructions:
    """Test _get_per_test_coverage_instructions."""

    def test_returns_instructions(self) -> None:
        """Should return language-specific commands."""
        result = _get_per_test_coverage_instructions()
        assert "coverage" in result.lower() or "pytest" in result.lower()
        assert "show_contexts" in result or "dynamic_context" in result
