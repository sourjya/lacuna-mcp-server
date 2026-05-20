"""Tests for performance benchmark guidance tool.

Covers: language-specific benchmark commands, targeted function commands.
"""

from lacuna_mcp_server.models.project_models import Language
from lacuna_mcp_server.tools.deep_checks import _get_benchmark_commands
from lacuna_mcp_server.tools.project_context import _project_context


class TestBenchmarkCommands:
    """Test _get_benchmark_commands."""

    def test_python_commands(self) -> None:
        """Should return pytest-benchmark commands for Python."""
        _project_context.languages = [Language.PYTHON]
        result = _get_benchmark_commands()
        assert "pytest-benchmark" in result or "benchmark" in result

    def test_javascript_commands(self) -> None:
        """Should return vitest bench or similar for JS."""
        _project_context.languages = [Language.JAVASCRIPT]
        result = _get_benchmark_commands()
        assert "bench" in result.lower()

    def test_java_commands(self) -> None:
        """Should return JMH commands for Java."""
        _project_context.languages = [Language.JAVA]
        result = _get_benchmark_commands()
        assert "jmh" in result.lower()

    def test_targeted_function(self) -> None:
        """Should include targeted function when provided."""
        _project_context.languages = [Language.PYTHON]
        result = _get_benchmark_commands(target_function="process_payment")
        assert "process_payment" in result

    def test_no_languages(self) -> None:
        """Should handle no languages gracefully."""
        result = _get_benchmark_commands()
        assert "no language" in result.lower() or "set project context" in result.lower()
