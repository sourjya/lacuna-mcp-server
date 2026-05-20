"""Tests for fuzz/property testing guidance tool.

Covers: language-specific fuzz/property testing commands.
"""

from lacuna_mcp_server.models.project_models import Language
from lacuna_mcp_server.tools.deep_checks import _get_fuzz_testing_commands
from lacuna_mcp_server.tools.project_context import _project_context


class TestFuzzTestingCommands:
    """Test _get_fuzz_testing_commands."""

    def test_python_commands(self) -> None:
        """Should return Hypothesis commands for Python."""
        _project_context.languages = [Language.PYTHON]
        result = _get_fuzz_testing_commands()
        assert "hypothesis" in result.lower()

    def test_javascript_commands(self) -> None:
        """Should return fast-check commands for JS."""
        _project_context.languages = [Language.JAVASCRIPT]
        result = _get_fuzz_testing_commands()
        assert "fast-check" in result.lower() or "fast_check" in result.lower()

    def test_rust_commands(self) -> None:
        """Should return cargo-fuzz for Rust."""
        _project_context.languages = [Language.RUST]
        result = _get_fuzz_testing_commands()
        assert "cargo" in result.lower() and "fuzz" in result.lower()

    def test_go_commands(self) -> None:
        """Should return go test -fuzz for Go."""
        _project_context.languages = [Language.GO]
        result = _get_fuzz_testing_commands()
        assert "fuzz" in result.lower()

    def test_no_languages(self) -> None:
        """Should handle no languages gracefully."""
        result = _get_fuzz_testing_commands()
        assert "no language" in result.lower() or "set project context" in result.lower()
