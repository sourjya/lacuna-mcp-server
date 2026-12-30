"""Tests for scan run history (`.lacuna/runs/`) and the run index (`.lacuna/index.json`).

Every full `lacuna scan` saves a timestamped copy of its findings and
appends one summary row to the index. Partial scans (`--file`, `--changed`)
touch neither, because a partial result would distort the trend.
"""

import json
import re
from pathlib import Path

import pytest

from lacuna_mcp_server.models.finding_models import Evidence, Finding, FindingCategory, GapType
from lacuna_mcp_server.scan import SCHEMA_VERSION, run_scan

_RUN_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.json$")


def _finding(fid: str, fp: str, path: str, blocking: bool = False) -> Finding:
    """A valid finding on one file."""
    return Finding(
        id=fid, category=FindingCategory.UNIT, title=f"No test for {path}",
        summary="s", gap_type=GapType.MISSING, rule_id="lacuna-unmapped-source",
        why="w", fix="f", fingerprint=fp, location=f"{path}:1",
        evidence=Evidence(files=[path]), blocking=blocking,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> Path:
    """A repo whose scan yields 3 findings, 1 of them blocking (baselined)."""
    import lacuna_mcp_server.scan as scan_module

    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")
    findings = [
        _finding("TG-001", "aaaaaaaaaaaa", "src/a.py", blocking=True),
        _finding("TG-002", "bbbbbbbbbbbb", "src/b.py"),
        _finding("TG-003", "cccccccccccc", "src/c.py"),
    ]
    monkeypatch.setattr(scan_module, "collect_findings", lambda: list(findings))
    (tmp_path / ".lacuna").mkdir()
    (tmp_path / ".lacuna" / "baseline.json").write_text(json.dumps({"fingerprints": ["aaaaaaaaaaaa"]}))
    return tmp_path


def _runs(root: Path) -> list[Path]:
    d = root / ".lacuna" / "runs"
    return sorted(d.iterdir()) if d.exists() else []


def _index(root: Path) -> dict:
    return json.loads((root / ".lacuna" / "index.json").read_text())


class TestRunHistory:
    def test_full_scan_saves_timestamped_copy(self, repo: Path) -> None:
        assert run_scan(str(repo)) == 0
        runs = _runs(repo)
        assert len(runs) == 1
        assert _RUN_NAME.match(runs[0].name), runs[0].name
        assert runs[0].read_text() == (repo / ".lacuna" / "findings.json").read_text()

    def test_two_scans_make_two_files(self, repo: Path) -> None:
        run_scan(str(repo))
        run_scan(str(repo))
        runs = _runs(repo)
        assert len(runs) == 2
        assert runs[0].name != runs[1].name

    def test_name_is_scan_start_time(self, repo: Path, monkeypatch) -> None:
        """The file is named for when the scan started, not when it wrote."""
        from datetime import datetime, timezone

        import lacuna_mcp_server.scan as scan_module

        start = datetime(2026, 12, 30, 21, 15, 0, tzinfo=timezone.utc)
        monkeypatch.setattr(scan_module, "_scan_start_time", lambda: start)
        run_scan(str(repo))
        assert [p.name for p in _runs(repo)] == ["2026-12-30-211500.json"]
        entry = _index(repo)["runs"][0]
        assert entry["timestamp"] == "2026-12-30T21:15:00+00:00"
        assert entry["file"] == "runs/2026-12-30-211500.json"

    def test_file_scan_saves_no_run(self, repo: Path) -> None:
        run_scan(str(repo), file_path="src/a.py")
        assert _runs(repo) == []

    def test_changed_scan_saves_no_run(self, repo: Path, monkeypatch) -> None:
        import lacuna_mcp_server.scan as scan_module

        monkeypatch.setattr(scan_module, "_changed_paths", lambda d, r: {"src/b.py"})
        run_scan(str(repo), changed="HEAD")
        assert _runs(repo) == []
        assert not (repo / ".lacuna" / "index.json").exists()


class TestRunIndex:
    def test_scan_appends_entry_with_counts(self, repo: Path) -> None:
        run_scan(str(repo))
        index = _index(repo)
        assert index["schema_version"] == SCHEMA_VERSION
        assert len(index["runs"]) == 1
        entry = index["runs"][0]
        assert (entry["total"], entry["blocking"], entry["advisory"]) == (3, 1, 2)
        assert isinstance(entry["duration_ms"], int) and entry["duration_ms"] >= 0
        assert (repo / ".lacuna" / entry["file"]).is_file()

    def test_second_scan_appends(self, repo: Path) -> None:
        run_scan(str(repo))
        run_scan(str(repo))
        files = [e["file"] for e in _index(repo)["runs"]]
        assert len(files) == 2 and files[0] != files[1]

    def test_file_scan_does_not_touch_index(self, repo: Path) -> None:
        run_scan(str(repo))
        before = (repo / ".lacuna" / "index.json").read_text()
        run_scan(str(repo), file_path="src/a.py")
        assert (repo / ".lacuna" / "index.json").read_text() == before

    def test_empty_index_is_valid(self, repo: Path) -> None:
        (repo / ".lacuna" / "index.json").write_text(json.dumps({"schema_version": "1.0", "runs": []}))
        run_scan(str(repo))
        assert len(_index(repo)["runs"]) == 1

    @pytest.mark.parametrize("bad", ["{not json", "[]", '{"runs": "x"}', ""])
    def test_corrupt_index_is_replaced(self, repo: Path, bad: str) -> None:
        (repo / ".lacuna" / "index.json").write_text(bad)
        assert run_scan(str(repo)) == 0
        index = _index(repo)
        assert index["schema_version"] == SCHEMA_VERSION
        assert len(index["runs"]) == 1


class TestTrendReportFromIndex:
    def test_trend_reads_runs_from_index(self, repo: Path, monkeypatch) -> None:
        """get_trend_report needs no file paths once scans have run."""
        import lacuna_mcp_server.scan as scan_module
        from lacuna_mcp_server.tools.diff_between_runs import _get_trend_report

        run_scan(str(repo))
        fewer = [_finding("TG-002", "bbbbbbbbbbbb", "src/b.py")]
        monkeypatch.setattr(scan_module, "collect_findings", lambda: list(fewer))
        (repo / ".lacuna" / "baseline.json").write_text(json.dumps({"fingerprints": []}))
        run_scan(str(repo))

        report = _get_trend_report(str(repo))
        assert "Runs analyzed**: 2" in report
        assert "Run 1: **3**" in report
        assert "Run 2: **1**" in report
        assert "Improving" in report

    def test_trend_without_index_explains(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.tools.diff_between_runs import _get_trend_report

        report = _get_trend_report(str(tmp_path))
        assert "lacuna scan" in report
