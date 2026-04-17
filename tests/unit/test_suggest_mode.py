"""Tests for lacuna_mcp_server.tools.suggest_mode.

Covers suggest mode tools that draft test skeletons, fixture designs,
and CI snippets without writing any files. Suggest mode is the middle
ground between review (read-only) and apply (writes files).
"""

import pytest

from lacuna_mcp_server.tools.gap_detector import _add_finding, _clear_findings, _findings
from lacuna_mcp_server.tools.project_context import _clear_project_context, _set_project_context
from lacuna_mcp_server.tools.scoring_engine import _reset_weights, _score_all_findings
from lacuna_mcp_server.tools.suggest_mode import (
    _suggest_ci_improvements,
    _suggest_fixture_design,
    _suggest_test_skeleton,
)


@pytest.fixture(autouse=True)
def _reset():
    _clear_findings()
    _clear_project_context()
    _reset_weights()
    yield
    _clear_findings()
    _clear_project_context()
    _reset_weights()


def _seed() -> str:
    """Create a finding and return its ID."""
    _set_project_context(languages=["Python"], test_runners=["pytest"])
    _add_finding(
        "unit", "No test for auth.py", "Missing unit test for authentication module",
        "missing", risk=4, evidence_files=["src/auth.py"],
    )
    _score_all_findings()
    return list(_findings.keys())[0]


# ──────────────────────────────────────────────
# suggest_test_skeleton
# ──────────────────────────────────────────────


class TestSuggestTestSkeleton:
    """Tests for _suggest_test_skeleton() - drafts test code without writing."""

    def test_returns_code_block(self) -> None:
        """Should return a markdown string containing a code block."""
        fid = _seed()
        result = _suggest_test_skeleton(fid)
        assert "```" in result

    def test_includes_test_function(self) -> None:
        """Generated skeleton should contain a test function."""
        fid = _seed()
        result = _suggest_test_skeleton(fid)
        assert "def test_" in result or "function" in result.lower()

    def test_references_source_file(self) -> None:
        """Skeleton should reference the source file from the finding's evidence."""
        fid = _seed()
        result = _suggest_test_skeleton(fid)
        assert "auth" in result.lower()

    def test_unknown_finding_returns_error(self) -> None:
        result = _suggest_test_skeleton("TG-999")
        assert "not found" in result.lower() or "error" in result.lower()

    def test_adapts_to_project_language(self) -> None:
        """Should generate Python-style code when project language is Python."""
        fid = _seed()
        result = _suggest_test_skeleton(fid)
        assert "def " in result or "import" in result


# ──────────────────────────────────────────────
# suggest_fixture_design
# ──────────────────────────────────────────────


class TestSuggestFixtureDesign:
    """Tests for _suggest_fixture_design() - drafts fixture/setup code."""

    def test_returns_markdown(self) -> None:
        fid = _seed()
        result = _suggest_fixture_design(fid)
        assert isinstance(result, str)
        assert len(result) > 20

    def test_includes_fixture_pattern(self) -> None:
        """Should suggest a fixture or setup pattern."""
        fid = _seed()
        result = _suggest_fixture_design(fid)
        assert "fixture" in result.lower() or "setup" in result.lower() or "mock" in result.lower()

    def test_unknown_finding_returns_error(self) -> None:
        result = _suggest_fixture_design("TG-999")
        assert "not found" in result.lower()


# ──────────────────────────────────────────────
# suggest_ci_improvements
# ──────────────────────────────────────────────


class TestSuggestCiImprovements:
    """Tests for _suggest_ci_improvements() - drafts CI config snippets."""

    def test_returns_markdown(self) -> None:
        result = _suggest_ci_improvements()
        assert isinstance(result, str)

    def test_includes_ci_suggestions(self) -> None:
        """Should include actionable CI improvement suggestions."""
        from lacuna_mcp_server.tools.ci_auditor import _add_ci_finding, _clear_ci_findings

        _clear_ci_findings()
        _add_ci_finding("No coverage step", "CI lacks coverage", risk=3, evidence_files=["ci.yml"])
        result = _suggest_ci_improvements()
        assert "coverage" in result.lower() or "ci" in result.lower()
        _clear_ci_findings()

    def test_empty_ci_findings(self) -> None:
        """Should handle no CI findings gracefully."""
        result = _suggest_ci_improvements()
        assert isinstance(result, str)
