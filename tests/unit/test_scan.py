"""Tests for the `lacuna scan` contract (tasks A1 and A3).

Covers deterministic findings output, the hints contract, blocking exit
codes and the shrink-only baseline ratchet.
"""

import json
from pathlib import Path

import pytest

from lacuna_mcp_server.models.finding_models import Finding, FindingCategory, GapType
from lacuna_mcp_server.scan import (
    SCHEMA_VERSION,
    build_findings_document,
    evaluate_gate,
    load_baseline,
    run_scan,
    update_baseline,
    validate_findings,
)


def _make_repo(root: Path) -> None:
    """Create a tiny Python repo with one unmapped source file."""
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("def main():\n    return 1\n")
    (root / "tests").mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")


def _finding(**overrides: object) -> Finding:
    """Build a valid finding for contract tests."""
    data: dict[str, object] = {
        "id": "TG-001",
        "category": FindingCategory.UNIT,
        "title": "No test for src/app.py",
        "summary": "No test for src/app.py",
        "gap_type": GapType.MISSING,
        "rule_id": "lacuna-unmapped-source",
        "why": "src/app.py has no mapped test file.",
        "fix": "Create tests/unit/test_app.py.",
        "fingerprint": "a3f9c1d27b04",
        "location": "src/app.py:1",
    }
    data.update(overrides)
    return Finding(**data)  # type: ignore[arg-type]


class TestDeterministicOutput:
    def test_two_scans_are_byte_identical(self, tmp_path: Path) -> None:
        _make_repo(tmp_path)
        assert run_scan(str(tmp_path)) == 0
        first = (tmp_path / ".lacuna" / "findings.json").read_bytes()
        assert run_scan(str(tmp_path)) == 0
        second = (tmp_path / ".lacuna" / "findings.json").read_bytes()
        assert first == second

    def test_findings_file_has_contract_fields_sorted_by_fingerprint(self, tmp_path: Path) -> None:
        _make_repo(tmp_path)
        assert run_scan(str(tmp_path)) == 0
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        assert data["schema_version"] == SCHEMA_VERSION
        assert data["findings"]
        fingerprints = [f["fingerprint"] for f in data["findings"]]
        assert fingerprints == sorted(fingerprints)
        required = {
            "schema_version",
            "fingerprint",
            "rule_id",
            "why",
            "fix",
            "location",
            "blocking",
            "source",
        }
        for finding in data["findings"]:
            assert required <= set(finding)
            assert finding["why"]
            assert finding["fix"]
            assert finding["source"] in {"tool", "model"}


class TestHintValidation:
    def test_empty_why_raises(self) -> None:
        finding = _finding()
        finding.why = ""
        with pytest.raises(ValueError, match="why"):
            validate_findings([finding])

    def test_empty_fix_raises(self) -> None:
        finding = _finding()
        finding.fix = "   "
        with pytest.raises(ValueError, match="fix"):
            validate_findings([finding])

    def test_export_rejects_empty_hint(self) -> None:
        finding = _finding()
        finding.fix = ""
        with pytest.raises(ValueError, match="fix"):
            build_findings_document([finding], repo_root=Path("."))

    def test_every_rule_has_a_fix_entry(self) -> None:
        rules_dir = Path(__file__).parents[2] / "lacuna_mcp_server" / "rules"
        for rule_file in sorted(rules_dir.glob("*.yml")):
            blocks = rule_file.read_text().split("\n  - id:")[1:]
            assert blocks, f"no rules found in {rule_file.name}"
            for block in blocks:
                assert "\n    fix:" in block, f"missing fix in {rule_file.name}: {block.splitlines()[0]}"


class TestGate:
    def test_clean_scan_exits_zero(self) -> None:
        code, new_blocking, stale = evaluate_gate([], baseline=set())
        assert (code, new_blocking, stale) == (0, [], [])

    def test_new_blocking_finding_exits_one(self) -> None:
        finding = _finding(blocking=True)
        code, new_blocking, _ = evaluate_gate([finding], baseline=set())
        assert code == 1
        assert [f.fingerprint for f in new_blocking] == [finding.fingerprint]

    def test_baseline_fingerprint_is_not_new(self) -> None:
        finding = _finding(blocking=True)
        code, new_blocking, _ = evaluate_gate([finding], baseline={finding.fingerprint})
        assert code == 0
        assert new_blocking == []

    def test_stale_baseline_fingerprint_fails(self) -> None:
        code, _, stale = evaluate_gate([], baseline={"000000000000"})
        assert code == 1
        assert stale == ["000000000000"]

    def test_scan_exits_one_on_blocking_finding(self, tmp_path: Path, monkeypatch) -> None:
        """The CLI path returns 1 when a blocking finding is not baselined."""
        _make_repo(tmp_path)
        import lacuna_mcp_server.scan as scan_module

        real_collect = scan_module.collect_findings
        monkeypatch.setattr(
            scan_module,
            "collect_findings",
            lambda: real_collect() + [_finding(blocking=True)],
        )
        assert run_scan(str(tmp_path)) == 1

    def test_model_findings_are_never_blocking(self) -> None:
        finding = _finding(blocking=True, source="model")
        code, new_blocking, _ = evaluate_gate([finding], baseline=set())
        assert code == 0
        assert new_blocking == []


class TestChangedScope:
    def test_scan_makes_no_network_calls(self, tmp_path: Path, monkeypatch) -> None:
        """The scan path opens no sockets."""
        import socket

        _make_repo(tmp_path)

        def _blocked(*args: object, **kwargs: object) -> None:
            raise AssertionError("network access during scan")

        monkeypatch.setattr(socket, "create_connection", _blocked)
        monkeypatch.setattr(socket.socket, "connect", _blocked)
        assert run_scan(str(tmp_path)) == 0

    def test_changed_ref_only_reports_changed_files(self, tmp_path: Path) -> None:
        """--changed REF keeps findings for files that differ from REF."""
        import subprocess

        _make_repo(tmp_path)
        (tmp_path / "src" / "other.py").write_text("def other():\n    return 2\n")
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.email=test@example.com",
                "-c",
                "user.name=test",
                "commit",
                "-qm",
                "initial",
            ],
            cwd=tmp_path,
            check=True,
        )
        (tmp_path / "src" / "app.py").write_text("def main():\n    return 2\n")

        assert run_scan(str(tmp_path), changed="HEAD") == 0
        # Scoped results go to findings.scoped.json; findings.json is full-scan only.
        data = json.loads((tmp_path / ".lacuna" / "findings.scoped.json").read_text())
        assert data["scope"] == {"changed": "HEAD"}
        assert data["findings"]
        assert all(f["location"].startswith("src/app.py:") for f in data["findings"])


class TestBaseline:
    def test_update_baseline_only_shrinks(self, tmp_path: Path) -> None:
        baseline = tmp_path / "baseline.json"
        baseline.write_text(json.dumps({"fingerprints": ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]}))
        current = [_finding(fingerprint="bbbbbbbbbbbb")]
        update_baseline(baseline, current)
        assert load_baseline(baseline) == {"bbbbbbbbbbbb"}

    def test_update_baseline_never_adds_new_fingerprints(self, tmp_path: Path) -> None:
        baseline = tmp_path / "baseline.json"
        baseline.write_text(json.dumps({"fingerprints": ["aaaaaaaaaaaa"]}))
        current = [_finding(fingerprint="cccccccccccc")]
        update_baseline(baseline, current)
        assert load_baseline(baseline) == set()


# ──────────────────────────────────────────────
# Scoped runs must not damage the baseline or the full findings file
# ──────────────────────────────────────────────


def _two_file_findings() -> list[Finding]:
    """Two non-blocking findings on two different files, for scope tests."""
    from lacuna_mcp_server.models.finding_models import Evidence

    return [
        _finding(
            id="TG-001", fingerprint="aaaaaaaaaaaa", location="src/a.py:1",
            evidence=Evidence(files=["src/a.py"]),
        ),
        _finding(
            id="TG-002", fingerprint="bbbbbbbbbbbb", location="src/b.py:1",
            evidence=Evidence(files=["src/b.py"]),
        ),
    ]


@pytest.fixture
def two_file_repo(tmp_path: Path, monkeypatch) -> Path:
    """A repo whose scan always yields the two findings above, baselined."""
    import lacuna_mcp_server.scan as scan_module

    _make_repo(tmp_path)
    monkeypatch.setattr(scan_module, "collect_findings", _two_file_findings)
    (tmp_path / ".lacuna").mkdir()
    (tmp_path / ".lacuna" / "baseline.json").write_text(
        json.dumps({"fingerprints": ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]})
    )
    return tmp_path


class TestScopedScanSafety:
    def test_file_scope_does_not_report_other_files_as_stale(self, two_file_repo: Path) -> None:
        """Baseline entries for out-of-scope files are not stale (finding 3)."""
        assert run_scan(str(two_file_repo), file_path="src/a.py") == 0

    def test_stale_entry_still_fails_a_scoped_run(self, two_file_repo: Path) -> None:
        """A fingerprint gone from the whole repo is still stale in a scoped run."""
        baseline = two_file_repo / ".lacuna" / "baseline.json"
        baseline.write_text(
            json.dumps({"fingerprints": ["aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"]})
        )
        assert run_scan(str(two_file_repo), file_path="src/a.py") == 1

    def test_update_baseline_with_file_scope_is_refused(self, two_file_repo: Path) -> None:
        """--update-baseline with --file exits 2 and leaves the baseline alone (finding 4)."""
        from lacuna_mcp_server.cli import main

        baseline = two_file_repo / ".lacuna" / "baseline.json"
        before = baseline.read_text()
        code = main(["scan", str(two_file_repo), "--file", "src/a.py", "--update-baseline"])
        assert code == 2
        assert baseline.read_text() == before

    def test_update_baseline_with_changed_scope_is_refused(self, two_file_repo: Path) -> None:
        with pytest.raises(ValueError, match="update-baseline"):
            run_scan(str(two_file_repo), changed="HEAD", update=True)

    def test_file_scan_keeps_full_findings_file(self, two_file_repo: Path) -> None:
        """A per-save --file scan must not overwrite the full findings (finding 5)."""
        assert run_scan(str(two_file_repo)) == 0
        findings_file = two_file_repo / ".lacuna" / "findings.json"
        full = findings_file.read_text()
        assert len(json.loads(full)["findings"]) == 2
        assert run_scan(str(two_file_repo), file_path="src/a.py") == 0
        assert findings_file.read_text() == full

    def test_changed_scope_does_not_report_other_files_as_stale(
        self, two_file_repo: Path, monkeypatch
    ) -> None:
        """--changed with a baselined finding on an unchanged file exits 0."""
        import lacuna_mcp_server.scan as scan_module

        monkeypatch.setattr(scan_module, "_changed_paths", lambda d, r: {"src/a.py"})
        assert run_scan(str(two_file_repo), changed="HEAD") == 0

    def test_changed_scan_keeps_full_findings_file(self, two_file_repo: Path, monkeypatch) -> None:
        """A --changed scan must not overwrite findings.json; it writes the scoped file."""
        import lacuna_mcp_server.scan as scan_module

        monkeypatch.setattr(scan_module, "_changed_paths", lambda d, r: {"src/a.py"})
        assert run_scan(str(two_file_repo)) == 0
        findings_file = two_file_repo / ".lacuna" / "findings.json"
        full = findings_file.read_text()
        assert run_scan(str(two_file_repo), changed="HEAD") == 0
        assert findings_file.read_text() == full
        scoped = json.loads((two_file_repo / ".lacuna" / "findings.scoped.json").read_text())
        assert scoped["scope"] == {"changed": "HEAD"}
        assert [f["fingerprint"] for f in scoped["findings"]] == ["aaaaaaaaaaaa"]

    def test_file_scan_writes_scoped_file_with_scope(self, two_file_repo: Path) -> None:
        assert run_scan(str(two_file_repo), file_path="src/b.py") == 0
        scoped = json.loads((two_file_repo / ".lacuna" / "findings.scoped.json").read_text())
        assert scoped["scope"] == {"file": "src/b.py"}
        assert [f["fingerprint"] for f in scoped["findings"]] == ["bbbbbbbbbbbb"]
        assert not (two_file_repo / ".lacuna" / "findings.json").exists()

    def test_write_findings_is_atomic(self, tmp_path: Path, monkeypatch) -> None:
        """A failed write leaves the old findings file intact, not truncated."""
        from lacuna_mcp_server import scan as scan_module

        scan_module.write_findings(tmp_path, [_finding()])
        target = tmp_path / ".lacuna" / "findings.json"
        before = target.read_text()

        real_write = Path.write_text

        def _half_write(self: Path, data: str, *args: object, **kwargs: object) -> int:
            # Simulate a kill mid-write: half the bytes land, then the write dies.
            real_write(self, data[: len(data) // 2])
            raise OSError("killed mid-write")

        monkeypatch.setattr(Path, "write_text", _half_write)
        with pytest.raises(OSError):
            scan_module.write_findings(tmp_path, [_finding()])
        assert target.read_text() == before
        assert [p.name for p in target.parent.iterdir()] == ["findings.json"]


# ──────────────────────────────────────────────
# Skip list and empty scans (v1.0.1 gate fixes, item 5)
# ──────────────────────────────────────────────


class TestScanRootUnderSkippedName:
    def test_repo_under_build_dir_reports_findings(self, tmp_path: Path) -> None:
        """A repo whose parent folder is named build is still scanned."""
        repo = tmp_path / "build" / "r"
        repo.mkdir(parents=True)
        (repo / "Makefile").write_text("lint:\n\truff check . || true\n")
        run_scan(str(repo))
        data = json.loads((repo / ".lacuna" / "findings.json").read_text())
        assert any(f["rule_id"] == "LG-02" for f in data["findings"])

    def test_scan_with_no_files_checked_exits_2(self, tmp_path: Path, capsys) -> None:
        """An empty tree is a tool error, not a silent pass."""
        from lacuna_mcp_server.cli import main

        assert main(["scan", str(tmp_path)]) == 2
        assert "no files" in capsys.readouterr().err



# ──────────────────────────────────────────────
# Behaviour tests for _finding_path (LCN-12 item 9: emptying it failed no test)
# ──────────────────────────────────────────────


class TestFindingPathBehaviour:
    """_finding_path picks the path a finding is reported against."""

    def _finding(self, **kwargs: object) -> Finding:
        return Finding(
            id="TG-001", category=FindingCategory.UNIT, title="t", summary="s", gap_type=GapType.MISSING, **kwargs
        )

    def test_prefers_first_evidence_file(self) -> None:
        from lacuna_mcp_server.models.finding_models import Evidence
        from lacuna_mcp_server.scan import _finding_path

        finding = self._finding(evidence=Evidence(files=["a.py", "b.py"]), affected_paths=["c.py"])
        assert _finding_path(finding) == "a.py"

    def test_falls_back_to_affected_path(self) -> None:
        from lacuna_mcp_server.scan import _finding_path

        assert _finding_path(self._finding(affected_paths=["c.py", "d.py"])) == "c.py"

    def test_empty_when_no_path(self) -> None:
        from lacuna_mcp_server.scan import _finding_path

        assert _finding_path(self._finding()) == ""


# ──────────────────────────────────────────────
# LCN-9 item 8: lacuna scan reads coverage before gap detection
# ──────────────────────────────────────────────


class TestScanReadsCoverage:
    """A covered file is not "no test"; a missing report is announced."""

    def _repo(self, tmp_path: Path) -> None:
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "logic.py").write_text("def add(a, b):\n    return a + b\n")

    def _unmapped(self, tmp_path: Path) -> list[str]:
        doc = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        return [f["location"] for f in doc["findings"] if f["rule_id"] == "lacuna-unmapped-source"]

    def test_without_coverage_file_is_flagged_and_scan_says_so(self, tmp_path: Path, capsys) -> None:
        self._repo(tmp_path)
        run_scan(str(tmp_path))
        assert any("pkg/logic.py" in loc for loc in self._unmapped(tmp_path))
        assert "no coverage report found" in capsys.readouterr().err

    def test_covered_file_is_not_flagged(self, tmp_path: Path, capsys) -> None:
        self._repo(tmp_path)
        (tmp_path / "coverage.xml").write_text(
            '<?xml version="1.0"?><coverage><sources><source>' + str(tmp_path) + "</source></sources>"
            '<packages><package><classes><class filename="pkg/logic.py" line-rate="1.0" branch-rate="1.0">'
            '<lines><line number="1" hits="1"/></lines></class></classes></package></packages></coverage>'
        )
        run_scan(str(tmp_path))
        assert self._unmapped(tmp_path) == []
        assert "coverage.xml" in capsys.readouterr().err
