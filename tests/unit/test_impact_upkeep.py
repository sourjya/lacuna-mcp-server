"""Tests for impact upkeep (LCN-10 step 6, ADR-001 decision 3).

When the code changes after setup, a scan reports new areas drafted at 4 or
5 that the impact file does not list, and file paths that no longer match
any file. Nothing is reported when there is no impact file yet.
"""

from pathlib import Path

from lacuna_mcp_server.impact.draft import run_impact_draft
from lacuna_mcp_server.impact.store import load_impact, save_impact
from lacuna_mcp_server.impact.upkeep import upkeep_lines, upkeep_report
from lacuna_mcp_server.scan import run_scan


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _setup(root: Path) -> None:
    _write(root, "app/utils/text.py", "def f():\n    return 1\n")
    _write(root, "pyproject.toml", "[project]\nname = 'fixture'\n")
    run_impact_draft(str(root))


class TestUpkeepReport:
    def test_no_impact_file_reports_nothing(self, tmp_path: Path) -> None:
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        assert upkeep_report(tmp_path) == {"new": [], "stale": []}

    def test_new_high_impact_area_is_reported(self, tmp_path: Path) -> None:
        _setup(tmp_path)
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        report = upkeep_report(tmp_path)
        assert [a["path"] for a in report["new"]] == ["app/billing/**"]

    def test_new_low_impact_area_is_not_reported(self, tmp_path: Path) -> None:
        _setup(tmp_path)
        _write(tmp_path, "app/misc/x.py", "y = 2\n")
        assert upkeep_report(tmp_path)["new"] == []

    def test_path_that_no_longer_matches_is_stale(self, tmp_path: Path) -> None:
        _setup(tmp_path)
        areas = load_impact(tmp_path)["areas"]
        areas.append({"path": "app/gone/**", "impact": 5, "source": "confirmed", "answer": "x"})
        save_impact(tmp_path, areas)
        assert upkeep_report(tmp_path)["stale"] == ["app/gone/**"]

    def test_lines_name_both_kinds(self, tmp_path: Path) -> None:
        _setup(tmp_path)
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        areas = load_impact(tmp_path)["areas"] + [{"path": "app/gone/**", "impact": 3, "source": "drafted"}]
        save_impact(tmp_path, areas)
        text = "\n".join(upkeep_lines(tmp_path))
        assert "app/billing/**" in text and "app/gone/**" in text


class TestScanReportsUpkeep:
    def test_scan_prints_upkeep_to_stderr(self, tmp_path: Path, capsys) -> None:
        _setup(tmp_path)
        (tmp_path / "tests").mkdir()
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        run_scan(str(tmp_path))
        err = capsys.readouterr().err
        assert "impact: new area app/billing/**" in err
