"""Tests for mutation testing guidance tool.

Covers: language-specific command generation, targeted module commands,
and handling of unsupported languages.
"""

from lacuna_mcp_server.models.project_models import Language
from lacuna_mcp_server.tools.deep_checks import _get_mutation_testing_commands
from lacuna_mcp_server.tools.project_context import _project_context

# ──────────────────────────────────────────────
# Command generation
# ──────────────────────────────────────────────


class TestMutationTestingCommands:
    """Test _get_mutation_testing_commands."""

    def test_python_commands(self) -> None:
        """Should return mutmut commands for Python projects."""
        _project_context.languages = [Language.PYTHON]
        result = _get_mutation_testing_commands()
        assert "mutmut" in result
        assert "mutmut run" in result

    def test_javascript_commands(self) -> None:
        """Should return Stryker commands for JS/TS projects."""
        _project_context.languages = [Language.JAVASCRIPT]
        result = _get_mutation_testing_commands()
        assert "stryker" in result.lower()

    def test_typescript_commands(self) -> None:
        """Should return Stryker commands for TypeScript projects."""
        _project_context.languages = [Language.TYPESCRIPT]
        result = _get_mutation_testing_commands()
        assert "stryker" in result.lower()

    def test_java_commands(self) -> None:
        """Should return PIT commands for Java projects."""
        _project_context.languages = [Language.JAVA]
        result = _get_mutation_testing_commands()
        assert "pitest" in result.lower() or "pit" in result.lower()

    def test_targeted_module(self) -> None:
        """Should include targeted module path when provided."""
        _project_context.languages = [Language.PYTHON]
        result = _get_mutation_testing_commands(target_module="src/auth.py")
        assert "auth" in result

    def test_targeted_python_uses_mutmut3_config(self) -> None:
        """mutmut 3 removed --paths-to-mutate; the target goes in setup.cfg (LCN-12)."""
        _project_context.languages = [Language.PYTHON]
        result = _get_mutation_testing_commands(target_module="src/auth.py")
        assert "--paths-to-mutate" not in result
        assert "source_paths = src/auth.py" in result
        assert "[mutmut]" in result and "setup.cfg" in result

    def test_targeted_js_has_no_setup_line(self) -> None:
        """Tools that take the target on the command line get no setup line."""
        _project_context.languages = [Language.JAVASCRIPT]
        result = _get_mutation_testing_commands(target_module="src/auth.ts")
        assert "**Set target**" not in result
        assert "--mutate 'src/auth.ts'" in result

    def test_no_languages_set(self) -> None:
        """Should handle no languages gracefully."""
        result = _get_mutation_testing_commands()
        assert "no language" in result.lower() or "set project context" in result.lower()

    def test_multi_language_project(self) -> None:
        """Should return commands for all detected languages."""
        _project_context.languages = [Language.PYTHON, Language.JAVASCRIPT]
        result = _get_mutation_testing_commands()
        assert "mutmut" in result
        assert "stryker" in result.lower()
