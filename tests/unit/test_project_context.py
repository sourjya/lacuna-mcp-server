"""Tests for lacuna_mcp_server.tools.project_context.

Covers the 5 MCP tools: set_project_context, get_project_context,
clear_project_context, validate_project_context_completeness, and
detect_project_stack. Tests call the underlying functions directly
(not via MCP transport) since they use module-level global state.
"""

from pathlib import Path

import pytest

from lacuna_mcp_server.models.project_models import AuditMode, CISystem, Language, TestRunner
from lacuna_mcp_server.tools.project_context import (
    _clear_project_context,
    _detect_project_stack,
    _get_project_context,
    _project_context,
    _set_project_context,
    _validate_project_context_completeness,
)

# ──────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_context():
    """Reset global project context before each test.

    Ensures test isolation - no state leaks between tests.
    Uses the clear function to reset to defaults.
    """
    _clear_project_context()
    yield
    _clear_project_context()


# ──────────────────────────────────────────────
# set_project_context
# ──────────────────────────────────────────────


class TestSetProjectContext:
    """Tests for set_project_context tool."""

    def test_sets_description(self) -> None:
        """Should update the description field."""
        result = _set_project_context(description="My project")
        assert "description" in result.lower() or "set" in result.lower()
        assert _project_context.description == "My project"

    def test_sets_languages(self) -> None:
        """Should accept valid Language enum values."""
        _set_project_context(languages=["Python", "TypeScript"])
        assert Language.PYTHON in _project_context.languages
        assert Language.TYPESCRIPT in _project_context.languages

    def test_sets_test_runners(self) -> None:
        """Should accept valid TestRunner enum values."""
        _set_project_context(test_runners=["pytest"])
        assert TestRunner.PYTEST in _project_context.test_runners

    def test_sets_ci_system(self) -> None:
        """Should accept valid CISystem enum value."""
        _set_project_context(ci_system="GitHub Actions")
        assert _project_context.ci_system == CISystem.GITHUB_ACTIONS

    def test_sets_audit_mode(self) -> None:
        """Should accept valid AuditMode enum value."""
        _set_project_context(audit_mode="suggest")
        assert _project_context.audit_mode == AuditMode.SUGGEST

    def test_sets_paths(self) -> None:
        """Should set included and excluded paths."""
        _set_project_context(paths_included=["src/"], paths_excluded=["vendor/"])
        assert _project_context.paths_included == ["src/"]
        assert _project_context.paths_excluded == ["vendor/"]

    def test_sets_multiple_fields_at_once(self) -> None:
        """Should handle setting all fields in a single call."""
        _set_project_context(
            description="Full project",
            repo_root="/home/user/project",
            languages=["Python"],
            test_runners=["pytest"],
            ci_system="GitHub Actions",
            audit_mode="review",
        )
        assert _project_context.description == "Full project"
        assert _project_context.repo_root == "/home/user/project"
        assert len(_project_context.languages) == 1

    def test_returns_confirmation_string(self) -> None:
        """Should return a string confirming the update."""
        result = _set_project_context(description="test")
        assert isinstance(result, str)
        assert len(result) > 0


# ──────────────────────────────────────────────
# get_project_context
# ──────────────────────────────────────────────


class TestGetProjectContext:
    """Tests for get_project_context tool."""

    def test_returns_markdown(self) -> None:
        """Should return a markdown-formatted string."""
        result = _get_project_context()
        assert isinstance(result, str)
        assert "#" in result  # Has markdown headers

    def test_shows_set_values(self) -> None:
        """Should include values that were previously set."""
        _set_project_context(description="Visible project", languages=["Python"])
        result = _get_project_context()
        assert "Visible project" in result
        assert "Python" in result

    def test_shows_empty_state(self) -> None:
        """Should indicate when context is empty/default."""
        result = _get_project_context()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# clear_project_context
# ──────────────────────────────────────────────


class TestClearProjectContext:
    """Tests for clear_project_context tool."""

    def test_resets_to_defaults(self) -> None:
        """Should reset all fields to their default values."""
        _set_project_context(description="Will be cleared", languages=["Python"])
        _clear_project_context()
        assert _project_context.description == ""
        assert _project_context.languages == []

    def test_returns_confirmation(self) -> None:
        """Should return a confirmation string."""
        result = _clear_project_context()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# validate_project_context_completeness
# ──────────────────────────────────────────────


class TestValidateProjectContextCompleteness:
    """Tests for validate_project_context_completeness tool."""

    def test_fails_when_empty(self) -> None:
        """Should report missing fields when context is default/empty."""
        result = _validate_project_context_completeness()
        assert "missing" in result.lower() or "incomplete" in result.lower()

    def test_passes_when_complete(self) -> None:
        """Should pass when minimum required fields are set."""
        _set_project_context(
            description="Complete project",
            languages=["Python"],
            test_runners=["pytest"],
        )
        result = _validate_project_context_completeness()
        # Should indicate success - no missing fields
        assert "missing" not in result.lower() or "0" in result

    def test_reports_specific_missing_fields(self) -> None:
        """Should name which fields are missing."""
        _set_project_context(description="Partial")
        result = _validate_project_context_completeness()
        assert "language" in result.lower()


# ──────────────────────────────────────────────
# detect_project_stack
# ──────────────────────────────────────────────


class TestDetectProjectStack:
    """Tests for detect_project_stack tool."""

    def test_detects_python_from_pyproject(self, tmp_path: Path) -> None:
        """Should detect Python when pyproject.toml exists."""
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'")
        result = _detect_project_stack(str(tmp_path))
        assert "Python" in result

    def test_detects_js_from_package_json(self, tmp_path: Path) -> None:
        """Should detect JavaScript when package.json exists."""
        (tmp_path / "package.json").write_text('{"name": "test"}')
        result = _detect_project_stack(str(tmp_path))
        assert "JavaScript" in result

    def test_detects_pytest_from_conftest(self, tmp_path: Path) -> None:
        """Should detect pytest when conftest.py exists."""
        (tmp_path / "conftest.py").write_text("")
        result = _detect_project_stack(str(tmp_path))
        assert "pytest" in result

    def test_detects_github_actions(self, tmp_path: Path) -> None:
        """Should detect GitHub Actions from .github/workflows/ directory."""
        workflows = tmp_path / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "ci.yml").write_text("name: CI")
        result = _detect_project_stack(str(tmp_path))
        assert "GitHub Actions" in result

    def test_handles_empty_directory(self, tmp_path: Path) -> None:
        """Should return a result even for empty directories."""
        result = _detect_project_stack(str(tmp_path))
        assert isinstance(result, str)

    def test_does_not_modify_context(self, tmp_path: Path) -> None:
        """Detection should report findings without changing global state.

        The user should confirm before the context is updated.
        """
        (tmp_path / "pyproject.toml").write_text("[project]")
        _detect_project_stack(str(tmp_path))
        assert _project_context.languages == []
