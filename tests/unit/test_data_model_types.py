"""Tests for lacuna_mcp_server.tools.data_model_types.

Covers the enum registry, list_data_models, and get_data_model_types
tools that let the LLM discover valid enum values for tool parameters.
"""

from lacuna_mcp_server.tools.data_model_types import (
    _get_data_model_types,
    _list_data_models,
)

# ──────────────────────────────────────────────
# list_data_models
# ──────────────────────────────────────────────


class TestListDataModels:
    """Tests for _list_data_models()."""

    def test_returns_string(self) -> None:
        """Should return a markdown string."""
        result = _list_data_models()
        assert isinstance(result, str)

    def test_includes_language(self) -> None:
        """Should list the Language model."""
        assert "Language" in _list_data_models()

    def test_includes_audit_mode(self) -> None:
        """Should list the AuditMode model."""
        assert "AuditMode" in _list_data_models()

    def test_includes_all_current_models(self) -> None:
        """Should include all 4 enums from project_models."""
        result = _list_data_models()
        for name in ["Language", "TestRunner", "CISystem", "AuditMode"]:
            assert name in result, f"Missing: {name}"


# ──────────────────────────────────────────────
# get_data_model_types
# ──────────────────────────────────────────────


class TestGetDataModelTypes:
    """Tests for _get_data_model_types()."""

    def test_returns_language_values(self) -> None:
        """Should return all Language enum values."""
        result = _get_data_model_types("Language")
        assert "Python" in result
        assert "JavaScript" in result

    def test_returns_audit_mode_values(self) -> None:
        """Should return all AuditMode enum values."""
        result = _get_data_model_types("AuditMode")
        assert "review" in result
        assert "suggest" in result
        assert "apply" in result

    def test_unknown_model_returns_error(self) -> None:
        """Should return an error message for unknown model names."""
        result = _get_data_model_types("NonExistent")
        assert "unknown" in result.lower() or "not found" in result.lower()

    def test_case_sensitive(self) -> None:
        """Model names should be case-sensitive (match class names)."""
        result = _get_data_model_types("language")  # lowercase
        assert "unknown" in result.lower() or "not found" in result.lower()

    def test_returns_markdown(self) -> None:
        """Should return markdown-formatted output."""
        result = _get_data_model_types("Language")
        assert isinstance(result, str)
        assert len(result) > 20
