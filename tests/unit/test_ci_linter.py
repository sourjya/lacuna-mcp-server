"""Tests for CI linter integration (spec-25).

Covers: linter availability check, subprocess execution, output parsing,
lint_ci_config tool, graceful skip when binary missing, finding creation.
"""

from unittest.mock import MagicMock, patch

from lacuna_mcp_server.tools.ci_auditor import (
    CI_LINTERS,
    _check_linter_available,
    _ci_findings,
    _lint_ci_config,
    _parse_actionlint_output,
    _parse_circleci_output,
    _parse_glab_output,
)

# ──────────────────────────────────────────────
# CI_LINTERS config
# ──────────────────────────────────────────────


class TestCILintersConfig:
    """Verify CI_LINTERS dispatch configuration."""

    def test_github_actions_linter_defined(self) -> None:
        assert "github_actions" in CI_LINTERS
        assert CI_LINTERS["github_actions"]["binary"] == "actionlint"

    def test_gitlab_linter_defined(self) -> None:
        assert "gitlab" in CI_LINTERS
        assert CI_LINTERS["gitlab"]["binary"] == "glab"

    def test_circleci_linter_defined(self) -> None:
        assert "circleci" in CI_LINTERS
        assert CI_LINTERS["circleci"]["binary"] == "circleci"


# ──────────────────────────────────────────────
# Linter availability check
# ──────────────────────────────────────────────


class TestLinterAvailability:
    """Test _check_linter_available function."""

    @patch("shutil.which", return_value="/usr/bin/actionlint")
    def test_available_binary(self, mock_which: MagicMock) -> None:
        """Should return True when binary is on PATH."""
        assert _check_linter_available("actionlint") is True

    @patch("shutil.which", return_value=None)
    def test_unavailable_binary(self, mock_which: MagicMock) -> None:
        """Should return False when binary is not on PATH."""
        assert _check_linter_available("actionlint") is False


# ──────────────────────────────────────────────
# Output parsers
# ──────────────────────────────────────────────


class TestActionlintParser:
    """Test _parse_actionlint_output."""

    def test_parse_valid_json(self) -> None:
        """Should parse actionlint JSON output into issue dicts."""
        stdout = (
            '[{"message":"shellcheck","filepath":".github/workflows/ci.yml",'
            '"line":10,"column":5,"kind":"expression"}]'
        )
        issues = _parse_actionlint_output(stdout)
        assert len(issues) == 1
        assert issues[0]["message"] == "shellcheck"
        assert issues[0]["line"] == 10

    def test_parse_empty_output(self) -> None:
        """Empty output means no issues."""
        issues = _parse_actionlint_output("")
        assert issues == []

    def test_parse_invalid_json(self) -> None:
        """Invalid JSON should return empty list, not crash."""
        issues = _parse_actionlint_output("not json")
        assert issues == []


class TestGlabParser:
    """Test _parse_glab_output."""

    def test_parse_valid_config(self) -> None:
        """'Syntax is correct' means no issues."""
        issues = _parse_glab_output("Syntax is correct", "")
        assert issues == []

    def test_parse_error(self) -> None:
        """Error output should produce an issue."""
        issues = _parse_glab_output("", "Error: jobs:build:script config should be a string")
        assert len(issues) == 1
        assert "jobs:build:script" in issues[0]["message"]


class TestCircleciParser:
    """Test _parse_circleci_output."""

    def test_parse_valid_config(self) -> None:
        """'is valid' means no issues."""
        issues = _parse_circleci_output("Config file at .circleci/config.yml is valid.", "")
        assert issues == []

    def test_parse_error(self) -> None:
        """Error output should produce an issue."""
        issues = _parse_circleci_output("", "Error: something wrong")
        assert len(issues) == 1


# ──────────────────────────────────────────────
# lint_ci_config tool
# ──────────────────────────────────────────────


class TestLintCIConfig:
    """Test _lint_ci_config function."""

    @patch("shutil.which", return_value=None)
    def test_graceful_skip_when_binary_missing(self, mock_which: MagicMock) -> None:
        """Should report 'unavailable' when linter binary not found."""
        result = _lint_ci_config(ci_system="github_actions", directory=".")
        assert "unavailable" in result.lower() or "not found" in result.lower()

    @patch("shutil.which", return_value=None)
    def test_no_findings_when_binary_missing(self, mock_which: MagicMock) -> None:
        """Should not create findings when linter is unavailable."""
        initial_count = len(_ci_findings)
        _lint_ci_config(ci_system="github_actions", directory=".")
        assert len(_ci_findings) == initial_count

    def test_invalid_ci_system(self) -> None:
        """Should return error for unknown CI system."""
        result = _lint_ci_config(ci_system="jenkins", directory=".")
        assert "error" in result.lower() or "unsupported" in result.lower()
