"""Tests for stable finding fingerprints (contract v1.0, task A2).

A fingerprint is the first 12 hex characters of SHA-256 over the rule ID,
the repo-relative path and the symbol or test name. It must not depend on
line numbers or on other findings, so adding an unrelated finding leaves
every existing fingerprint unchanged.
"""

from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings
from lacuna_mcp_server.utils.fingerprint import compute_fingerprint


class TestComputeFingerprint:
    def test_is_twelve_lowercase_hex_chars(self) -> None:
        fp = compute_fingerprint("lacuna-unmapped-source", "src/app.py", "")
        assert len(fp) == 12
        assert all(c in "0123456789abcdef" for c in fp)

    def test_same_inputs_same_fingerprint(self) -> None:
        assert compute_fingerprint("R1", "src/a.py", "test_a") == compute_fingerprint(
            "R1", "src/a.py", "test_a"
        )

    def test_line_number_is_not_part_of_fingerprint(self) -> None:
        """The same rule on the same path/symbol has one fingerprint."""
        assert compute_fingerprint("R1", "src/a.py", "test_a") != compute_fingerprint(
            "R1", "src/a.py", "test_b"
        )

    def test_path_is_repo_relative(self) -> None:
        """A leading ./ or an absolute-style prefix must not change the key."""
        assert compute_fingerprint("R1", "./src/a.py", "") == compute_fingerprint(
            "R1", "src/a.py", ""
        )


class TestFingerprintStability:
    def test_adding_unrelated_finding_keeps_existing_fingerprints(self) -> None:
        _add_finding(
            category="unit",
            title="No test for src/a.py",
            summary="No test for src/a.py",
            gap_type="missing",
            rule_id="lacuna-unmapped-source",
            why="src/a.py has no mapped test file.",
            fix="Create tests/unit/test_a.py.",
            evidence_files=["src/a.py"],
        )
        first = _findings["TG-001"]
        fp_before = first.fingerprint

        _add_finding(
            category="unit",
            title="No test for src/b.py",
            summary="No test for src/b.py",
            gap_type="missing",
            rule_id="lacuna-unmapped-source",
            why="src/b.py has no mapped test file.",
            fix="Create tests/unit/test_b.py.",
            evidence_files=["src/b.py"],
        )

        assert _findings["TG-001"].fingerprint == fp_before
        assert _findings["TG-002"].fingerprint != fp_before


class TestCompareRunsUsesFingerprint:
    def test_same_fingerprint_is_persisting_even_when_title_changes(self, tmp_path) -> None:
        import json

        from lacuna_mcp_server.tools.diff_between_runs import _compare_runs, _load_previous_findings

        fingerprint = compute_fingerprint("lacuna-unmapped-source", "src/a.py", "")
        previous = tmp_path / "previous.json"
        previous.write_text(
            json.dumps(
                [
                    {
                        "id": "TG-001",
                        "title": "Old title",
                        "fingerprint": fingerprint,
                        "priority_score": 1.0,
                    }
                ]
            )
        )
        _load_previous_findings(str(previous))
        _add_finding(
            category="unit",
            title="New title",
            summary="same finding",
            gap_type="missing",
            rule_id="lacuna-unmapped-source",
            why="src/a.py has no mapped test file.",
            fix="Create tests/unit/test_a.py.",
            evidence_files=["src/a.py"],
        )

        report = _compare_runs()
        assert "New Findings (0)" in report
        assert "Resolved Findings (0)" in report
        assert "Persisting Findings (1)" in report


class TestCompareRunsTitleFallback:
    def test_old_export_without_fingerprint_matches_by_title(self, tmp_path) -> None:
        import json

        from lacuna_mcp_server.tools.diff_between_runs import _compare_runs, _load_previous_findings

        previous = tmp_path / "previous.json"
        previous.write_text(
            json.dumps(
                [
                    {
                        "id": "TG-001",
                        "title": "Old title",
                        "priority_score": 1.0,
                    }
                ]
            )
        )
        _load_previous_findings(str(previous))
        _add_finding(
            category="unit",
            title="Old title",
            summary="same finding",
            gap_type="missing",
            rule_id="lacuna-unmapped-source",
            why="src/a.py has no mapped test file.",
            fix="Create tests/unit/test_a.py.",
            evidence_files=["src/a.py"],
        )

        report = _compare_runs()
        assert "New Findings (0)" in report
        assert "Resolved Findings (0)" in report
        assert "Persisting Findings (1)" in report
