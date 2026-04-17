"""Tests for lacuna_mcp_server.models.project_models.

Covers the four enums (Language, TestRunner, CISystem, AuditMode) and the
ProjectContext Pydantic model used in Phase 1 of the audit workflow.
"""

import pytest
from pydantic import ValidationError

from lacuna_mcp_server.models.project_models import (
    AuditMode,
    CISystem,
    Language,
    ProjectContext,
    TestRunner,
)

# ──────────────────────────────────────────────
# Enum value tests
# ──────────────────────────────────────────────


class TestLanguageEnum:
    """Language enum - supported programming languages for stack detection."""

    def test_has_python(self) -> None:
        assert Language.PYTHON == "Python"

    def test_has_javascript(self) -> None:
        assert Language.JAVASCRIPT == "JavaScript"

    def test_has_typescript(self) -> None:
        assert Language.TYPESCRIPT == "TypeScript"

    def test_has_other(self) -> None:
        """OTHER is the escape hatch for unlisted languages."""
        assert Language.OTHER == "Other"

    def test_minimum_language_count(self) -> None:
        """Should support at least the 11 languages from the master spec."""
        assert len(Language) >= 11


class TestTestRunnerEnum:
    """TestRunner enum - supported test frameworks for stack detection."""

    def test_has_pytest(self) -> None:
        assert TestRunner.PYTEST == "pytest"

    def test_has_jest(self) -> None:
        assert TestRunner.JEST == "Jest"

    def test_has_other(self) -> None:
        assert TestRunner.OTHER == "Other"

    def test_minimum_runner_count(self) -> None:
        """Should support at least the 8 runners from the master spec."""
        assert len(TestRunner) >= 8


class TestCISystemEnum:
    """CISystem enum - supported CI/CD platforms."""

    def test_has_github_actions(self) -> None:
        assert CISystem.GITHUB_ACTIONS == "GitHub Actions"

    def test_has_none(self) -> None:
        """NONE represents projects without CI - distinct from 'not yet detected'."""
        assert CISystem.NONE == "None"

    def test_minimum_ci_count(self) -> None:
        assert len(CISystem) >= 7


class TestAuditModeEnum:
    """AuditMode enum - review/suggest/apply permission levels."""

    def test_review_is_default_mode(self) -> None:
        """Review mode is read-only - the safe default."""
        assert AuditMode.REVIEW == "review"

    def test_has_suggest(self) -> None:
        assert AuditMode.SUGGEST == "suggest"

    def test_has_apply(self) -> None:
        assert AuditMode.APPLY == "apply"

    def test_exactly_three_modes(self) -> None:
        """Only three modes exist - no accidental additions."""
        assert len(AuditMode) == 3


# ──────────────────────────────────────────────
# ProjectContext model tests
# ──────────────────────────────────────────────


class TestProjectContext:
    """ProjectContext Pydantic model - holds Phase 1 audit scope."""

    def test_defaults_are_empty(self) -> None:
        """A fresh context should have sensible empty defaults."""
        ctx = ProjectContext()
        assert ctx.description == ""
        assert ctx.repo_root == ""
        assert ctx.languages == []
        assert ctx.test_runners == []
        assert ctx.ci_system is None
        assert ctx.audit_mode == AuditMode.REVIEW

    def test_default_branch_is_main(self) -> None:
        assert ProjectContext().default_branch == "main"

    def test_all_fields_set(self) -> None:
        """Should accept all fields when provided with valid enum values."""
        ctx = ProjectContext(
            description="My project",
            repo_root="/home/user/project",
            default_branch="develop",
            languages=[Language.PYTHON, Language.TYPESCRIPT],
            test_runners=[TestRunner.PYTEST],
            ci_system=CISystem.GITHUB_ACTIONS,
            package_managers=["uv"],
            frameworks=["FastAPI"],
            paths_included=["src/"],
            paths_excluded=["vendor/"],
            audit_mode=AuditMode.SUGGEST,
        )
        assert ctx.description == "My project"
        assert len(ctx.languages) == 2
        assert ctx.ci_system == CISystem.GITHUB_ACTIONS
        assert ctx.audit_mode == AuditMode.SUGGEST

    def test_rejects_invalid_language(self) -> None:
        """Should reject language values not in the enum."""
        with pytest.raises(ValidationError):
            ProjectContext(languages=["Brainfuck"])

    def test_rejects_invalid_audit_mode(self) -> None:
        """Should reject audit mode values not in the enum."""
        with pytest.raises(ValidationError):
            ProjectContext(audit_mode="destroy")

    def test_serialization_roundtrip(self) -> None:
        """Model should survive JSON serialization and deserialization."""
        ctx = ProjectContext(
            description="test",
            languages=[Language.PYTHON],
            ci_system=CISystem.GITHUB_ACTIONS,
        )
        data = ctx.model_dump()
        restored = ProjectContext(**data)
        assert restored == ctx
