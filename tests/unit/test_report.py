"""Tests for `lacuna report`, the standalone HTML trend report.

The report reads `.lacuna/index.json` and the run files it lists, and
writes one self-contained HTML file (inline CSS and SVG, no scripts or
external assets).
"""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.report import ReportError, build_report, run_report


def _finding(fp: str, title: str, blocking: bool = False) -> dict:
    """A findings-document entry with the fields the report reads."""
    return {"fingerprint": fp, "title": title, "location": f"{title}:1",
            "rule_id": "lacuna-unmapped-source", "blocking": blocking}


def _write_runs(root: Path, runs: list[tuple[str, list[dict], int]]) -> None:
    """Write run files plus an index. Each run is (stamp, findings, duration_ms)."""
    lacuna = root / ".lacuna"
    (lacuna / "runs").mkdir(parents=True, exist_ok=True)
    entries = []
    for stamp, findings, duration in runs:
        name = f"runs/{stamp}.json"
        (lacuna / name).write_text(json.dumps({"schema_version": "1.0", "findings": findings}))
        blocking = sum(1 for f in findings if f["blocking"])
        y, mo, d, hms = stamp[:4], stamp[5:7], stamp[8:10], stamp[11:]
        entries.append({
            "timestamp": f"{y}-{mo}-{d}T{hms[:2]}:{hms[2:4]}:{hms[4:]}+07:00",
            "file": name, "total": len(findings), "blocking": blocking,
            "advisory": len(findings) - blocking, "duration_ms": duration,
        })
    (lacuna / "index.json").write_text(json.dumps({"schema_version": "1.0", "runs": entries}))


RUN_A = [_finding("aaaaaaaaaaaa", "src/a.py", blocking=True), _finding("bbbbbbbbbbbb", "src/b.py")]
RUN_B = RUN_A + [_finding("cccccccccccc", "src/c.py", blocking=True)]
RUN_C = [_finding("cccccccccccc", "src/c.py", blocking=True)]


@pytest.fixture
def populated(tmp_path: Path) -> Path:
    """Three runs: 2 findings, then 3 (+1), then 1 (-2)."""
    _write_runs(tmp_path, [
        ("2026-12-28-090000", RUN_A, 1200),
        ("2026-12-29-090000", RUN_B, 1500),
        ("2026-12-30-090000", RUN_C, 900),
    ])
    return tmp_path


class _Checker(HTMLParser):
    """Collects tags and flags anything that would load an external asset."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.external: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self.tags.append(tag)
        for name, value in attrs:
            if name in {"src", "href"} and value and not value.startswith("#"):
                self.external.append(f"{tag} {name}={value}")


def _parse(html: str) -> _Checker:
    checker = _Checker()
    checker.feed(html)
    return checker


def _rows(html: str) -> list[str]:
    """Body rows of the run table."""
    table = html.split('<table class="runs">', 1)[1].split("</table>", 1)[0]
    body = table.split("<tbody>", 1)[1]
    return re.findall(r"<tr>.*?</tr>", body, flags=re.S)


class TestPopulatedReport:
    def test_writes_valid_standalone_html(self, populated: Path) -> None:
        assert run_report(str(populated)) == 0
        out = populated / ".lacuna" / "reports" / "trend.html"
        html = out.read_text()
        assert html.startswith("<!DOCTYPE html>")
        checker = _parse(html)
        assert {"html", "head", "body", "style", "table"} <= set(checker.tags)
        assert "script" not in checker.tags
        assert checker.external == []
        assert "prefers-color-scheme: dark" in html
        assert 'name="viewport"' in html

    def test_summary_header(self, populated: Path) -> None:
        html = build_report(populated / ".lacuna")
        assert "3 runs" in html
        assert "2026-12-28" in html and "2026-12-30" in html
        assert "Improving" in html  # 2 findings -> 1 finding

    def test_contains_svg_chart_with_two_series(self, populated: Path) -> None:
        html = build_report(populated / ".lacuna")
        assert "<svg" in html
        assert 'class="line blocking"' in html
        assert 'class="line advisory"' in html
        assert "Findings" in html  # y-axis label

    def test_run_table_row_count(self, populated: Path) -> None:
        assert len(_rows(build_report(populated / ".lacuna"))) == 3

    def test_delta_arrows(self, populated: Path) -> None:
        rows = _rows(build_report(populated / ".lacuna"))
        assert "▲" not in rows[0] and "▼" not in rows[0]
        assert "▲ 1" in rows[1]
        assert "▼ 2" in rows[2]

    def test_new_and_fixed_since_first_run(self, populated: Path) -> None:
        html = build_report(populated / ".lacuna")
        new = html.split('id="new"', 1)[1].split("</section>", 1)[0]
        fixed = html.split('id="fixed"', 1)[1].split("</section>", 1)[0]
        assert "src/c.py" in new and "src/a.py" not in new
        assert "src/a.py" in fixed and "src/b.py" in fixed and "src/c.py" not in fixed

    def test_finding_text_is_escaped(self, tmp_path: Path) -> None:
        evil = [_finding("dddddddddddd", "<script>alert(1)</script>")]
        _write_runs(tmp_path, [("2026-12-29-090000", [], 10), ("2026-12-30-090000", evil, 10)])
        html = build_report(tmp_path / ".lacuna")
        assert "<script>" not in html
        assert "&lt;script&gt;" in html


class TestEmptyAndErrors:
    def test_empty_index_gives_no_data_page(self, tmp_path: Path) -> None:
        (tmp_path / ".lacuna").mkdir()
        (tmp_path / ".lacuna" / "index.json").write_text('{"schema_version": "1.0", "runs": []}')
        assert run_report(str(tmp_path)) == 0
        html = (tmp_path / ".lacuna" / "reports" / "trend.html").read_text()
        assert "No scan runs yet" in html
        assert "<svg" not in html

    def test_output_flag_writes_custom_path(self, populated: Path) -> None:
        target = populated / "out" / "my-report.html"
        assert main(["report", str(populated), "--output", str(target)]) == 0
        assert "<svg" in target.read_text()
        assert not (populated / ".lacuna" / "reports").exists()

    def test_missing_index_exits_two(self, tmp_path: Path, capsys) -> None:
        assert main(["report", str(tmp_path)]) == 2
        assert "index.json" in capsys.readouterr().err

    def test_corrupt_index_exits_two(self, tmp_path: Path, capsys) -> None:
        (tmp_path / ".lacuna").mkdir()
        (tmp_path / ".lacuna" / "index.json").write_text("{not json")
        assert main(["report", str(tmp_path)]) == 2
        assert "error" in capsys.readouterr().err.lower()

    def test_build_report_raises_report_error(self, tmp_path: Path) -> None:
        with pytest.raises(ReportError):
            build_report(tmp_path / ".lacuna")
