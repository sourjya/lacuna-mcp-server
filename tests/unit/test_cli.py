"""Tests for the `lacuna` console entry point (task A1)."""

from pathlib import Path

from lacuna_mcp_server.cli import main


class TestScanCommand:
    def test_scan_prints_hints_and_report_path(self, tmp_path: Path, capsys) -> None:
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "app.py").write_text("def main():\n    return 1\n")
        (tmp_path / "tests").mkdir()
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")

        code = main(["scan", str(tmp_path)])
        out = capsys.readouterr().out

        assert code == 0
        assert "why:" in out
        assert "fix:" in out
        assert str(tmp_path / ".lacuna" / "findings.json") in out

    def test_scan_tool_error_exits_two(self, tmp_path: Path, capsys) -> None:
        missing = tmp_path / "does-not-exist"
        code = main(["scan", str(missing)])
        assert code == 2
        assert "error" in capsys.readouterr().err.lower()
