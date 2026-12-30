"""Tests for the changed-untested check (LCN-10 step 8, ADR-001).

`lacuna scan --changed REF` joins `git diff REF` to the coverage report and
flags files whose changed lines no test executed.
"""

import json
import subprocess
from pathlib import Path

import pytest

from lacuna_mcp_server.scan import run_scan
from lacuna_mcp_server.tools.changed_untested import _changed_lines
from lacuna_mcp_server.tools.coverage_analyzer import _parse_cobertura_xml, _parse_coverage_py_json, _parse_lcov

_APP_V1 = "def main():\n    return 1\n"
_APP_V2 = "def main():\n    return 1\n\n\ndef added():\n    return 2\n"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def _cobertura(missed: list[int], covered: list[int]) -> str:
    lines = "".join(f'<line number="{n}" hits="0"/>' for n in missed)
    lines += "".join(f'<line number="{n}" hits="1"/>' for n in covered)
    return (
        '<?xml version="1.0" ?><coverage branches-valid="0"><sources><source>.</source></sources>'
        '<packages><package name="src"><classes>'
        f'<class name="app.py" filename="src/app.py" line-rate="0.5" branch-rate="0"><lines>{lines}</lines></class>'
        "</classes></package></packages></coverage>"
    )


def _repo(root: Path, coverage_xml: str) -> None:
    """A git repo with one committed file, then a change and a coverage report."""
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src" / "app.py").write_text(_APP_V1)
    (root / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")
    _git(root, "init", "-q")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "v1")
    (root / "src" / "app.py").write_text(_APP_V2)
    (root / "coverage.xml").write_text(coverage_xml)


def _changed_untested(root: Path) -> list[dict]:
    data = json.loads((root / ".lacuna" / "findings.scoped.json").read_text())
    return [f for f in data["findings"] if f["rule_id"] == "lacuna-changed-untested"]


class TestMissedLinesParsed:
    def test_cobertura(self) -> None:
        (fc,) = _parse_cobertura_xml(_cobertura([5, 6], [1, 2]))
        assert fc.missed_lines == (5, 6)

    def test_lcov(self) -> None:
        (fc,) = _parse_lcov("SF:src/app.py\nDA:1,3\nDA:5,0\nDA:6,0\nLF:3\nLH:1\nend_of_record\n")
        assert fc.missed_lines == (5, 6)

    def test_coverage_py_json(self) -> None:
        report = {
            "files": {"src/app.py": {"summary": {"num_statements": 3, "covered_lines": 1}, "missing_lines": [6, 5]}}
        }
        (fc,) = _parse_coverage_py_json(json.dumps(report))
        assert fc.missed_lines == (5, 6)


class TestChangedLines:
    def test_added_lines_are_listed(self, tmp_path: Path) -> None:
        _repo(tmp_path, _cobertura([], []))
        assert _changed_lines(tmp_path, "HEAD", "src/app.py") == {3, 4, 5, 6}

    def test_untracked_file_is_wholly_changed(self, tmp_path: Path) -> None:
        # Found dogfooding: git diff shows nothing for a new file, so every line counts.
        _repo(tmp_path, _cobertura([], []))
        (tmp_path / "src" / "new.py").write_text("a = 1\nb = 2\n")
        assert _changed_lines(tmp_path, "HEAD", "src/new.py") == {1, 2}

    def test_bad_ref_is_an_error_not_a_pass(self, tmp_path: Path) -> None:
        _repo(tmp_path, _cobertura([], []))
        with pytest.raises(RuntimeError, match="could not diff"):
            _changed_lines(tmp_path, "no-such-ref", "src/app.py")


class TestScanChangedUntested:
    def test_flags_changed_lines_no_test_ran(self, tmp_path: Path) -> None:
        _repo(tmp_path, _cobertura(missed=[5, 6], covered=[1, 2]))
        run_scan(str(tmp_path), changed="HEAD")
        (finding,) = _changed_untested(tmp_path)
        assert finding["location"] == "src/app.py:5"
        assert finding["pillars"] == ["R"]
        assert "5-6" in finding["summary"]

    def test_quiet_when_changed_lines_are_covered(self, tmp_path: Path) -> None:
        _repo(tmp_path, _cobertura(missed=[], covered=[1, 2, 5, 6]))
        run_scan(str(tmp_path), changed="HEAD")
        assert _changed_untested(tmp_path) == []

    def test_full_scan_without_ref_does_not_run_it(self, tmp_path: Path) -> None:
        _repo(tmp_path, _cobertura(missed=[5, 6], covered=[1, 2]))
        run_scan(str(tmp_path))
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        assert not [f for f in data["findings"] if f["rule_id"] == "lacuna-changed-untested"]
