"""Tests for execute_full_audit in step_orchestrator.

Covers the CI-friendly tool that runs all phases end-to-end.
"""

from pathlib import Path

from lacuna_mcp_server.tools.step_orchestrator import _execute_full_audit


class TestExecuteFullAudit:
    def test_returns_markdown(self, tmp_path: Path) -> None:
        """Should return a markdown summary of the full audit."""
        result = _execute_full_audit(str(tmp_path))
        assert isinstance(result, str)
        assert "#" in result

    def test_runs_on_python_project(self, tmp_path: Path) -> None:
        """Should detect and scan a Python project."""
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").write_text("def main(): pass")
        tests = tmp_path / "tests"
        tests.mkdir()
        (tests / "test_app.py").write_text("def test_main(): pass")
        (tmp_path / "pyproject.toml").write_text("[project]\nname='test'")

        result = _execute_full_audit(str(tmp_path))
        assert "Phase" in result or "finding" in result.lower() or "complete" in result.lower()

    def test_handles_empty_directory(self, tmp_path: Path) -> None:
        """Should handle empty directories without crashing."""
        result = _execute_full_audit(str(tmp_path))
        assert isinstance(result, str)
