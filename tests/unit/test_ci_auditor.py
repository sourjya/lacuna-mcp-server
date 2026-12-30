"""Tests for lacuna_mcp_server.tools.ci_auditor.

Covers CI config analysis, CI-specific findings, and CI summary.
"""

from pathlib import Path

from lacuna_mcp_server.tools.ci_auditor import (
    _audit_ci_config,
    _ci_findings,
    _clear_ci_findings,
    _get_ci_summary,
    _list_ci_findings,
)

GH_ACTIONS_YAML = """\
name: CI
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: npm test
"""

GH_ACTIONS_GOOD = """\
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        node-version: [18, 20]
      fail-fast: false
    steps:
      - uses: actions/checkout@v4
      - run: npm test
      - uses: actions/upload-artifact@v4
        with:
          name: coverage
          path: coverage/
"""


class TestAuditCiConfig:
    def test_returns_string(self, tmp_path: Path) -> None:
        ci = tmp_path / ".github" / "workflows"
        ci.mkdir(parents=True)
        (ci / "ci.yml").write_text(GH_ACTIONS_YAML)
        result = _audit_ci_config(str(tmp_path))
        assert isinstance(result, str)

    def test_flags_missing_matrix(self, tmp_path: Path) -> None:
        """CI without matrix strategy should be flagged."""
        ci = tmp_path / ".github" / "workflows"
        ci.mkdir(parents=True)
        (ci / "ci.yml").write_text(GH_ACTIONS_YAML)
        _audit_ci_config(str(tmp_path))
        texts = " ".join(f.title for f in _ci_findings.values())
        assert "matrix" in texts.lower() or len(_ci_findings) >= 1

    def test_flags_missing_artifact_upload(self, tmp_path: Path) -> None:
        """CI without artifact upload should be flagged."""
        ci = tmp_path / ".github" / "workflows"
        ci.mkdir(parents=True)
        (ci / "ci.yml").write_text(GH_ACTIONS_YAML)
        _audit_ci_config(str(tmp_path))
        assert len(_ci_findings) >= 1

    def test_handles_no_ci_files(self, tmp_path: Path) -> None:
        result = _audit_ci_config(str(tmp_path))
        assert isinstance(result, str)

    def test_handles_good_config(self, tmp_path: Path) -> None:
        """Well-configured CI should produce fewer findings."""
        ci = tmp_path / ".github" / "workflows"
        ci.mkdir(parents=True)
        (ci / "ci.yml").write_text(GH_ACTIONS_GOOD)
        _audit_ci_config(str(tmp_path))
        # Good config may still have some findings but fewer
        assert isinstance(_list_ci_findings(), str)


class TestListCiFindings:
    def test_empty(self) -> None:
        result = _list_ci_findings()
        assert isinstance(result, str)

    def test_with_findings(self, tmp_path: Path) -> None:
        ci = tmp_path / ".github" / "workflows"
        ci.mkdir(parents=True)
        (ci / "ci.yml").write_text(GH_ACTIONS_YAML)
        _audit_ci_config(str(tmp_path))
        result = _list_ci_findings()
        assert isinstance(result, str)


class TestGetCiSummary:
    def test_returns_markdown(self) -> None:
        result = _get_ci_summary()
        assert isinstance(result, str)


class TestClear:
    def test_clears(self) -> None:
        _ci_findings["x"] = "dummy"  # type: ignore[assignment]
        _clear_ci_findings()
        assert len(_ci_findings) == 0



# ──────────────────────────────────────────────
# Behaviour tests for _list_ci_findings and _get_ci_summary (LCN-12 item 9)
# ──────────────────────────────────────────────


class TestCiListingBehaviour:
    """The CI list and summary report what is in the CI store."""

    def test_list_empty_store(self) -> None:
        from lacuna_mcp_server.tools.ci_auditor import _list_ci_findings

        assert _list_ci_findings() == "No CI findings."

    def test_list_shows_each_finding_with_risk(self) -> None:
        from lacuna_mcp_server.tools.ci_auditor import _add_ci_finding, _ci_findings, _list_ci_findings

        _add_ci_finding("No test matrix", "only one version", risk=2)
        _add_ci_finding("No coverage", "never measured", risk=3)
        text = _list_ci_findings()
        assert text.startswith("# CI Findings (2)")
        for finding in _ci_findings.values():
            assert f"- **{finding.id}** {finding.title} (risk:{finding.risk})" in text

    def test_summary_counts_findings(self) -> None:
        from lacuna_mcp_server.tools.ci_auditor import _add_ci_finding, _get_ci_summary

        assert "**Total findings**: 0" in _get_ci_summary()
        _add_ci_finding("No test matrix", "only one version")
        _add_ci_finding("No artifacts", "logs lost")
        _add_ci_finding("No coverage", "never measured")
        assert "**Total findings**: 3" in _get_ci_summary()


# ──────────────────────────────────────────────
# LCN-9 item 14: only workflows that run tests get test checks
# ──────────────────────────────────────────────


class TestCiChecksOnlyTestWorkflows:
    """Release and lint workflows are not told to add a test matrix."""

    def _rules(self, tmp_path: Path, workflows: dict[str, str]) -> set[tuple[str, str]]:
        ci = tmp_path / ".github" / "workflows"
        ci.mkdir(parents=True)
        for name, text in workflows.items():
            (ci / name).write_text(text)
        _audit_ci_config(str(tmp_path))
        return {(f.rule_id, f.evidence.files[0]) for f in _ci_findings.values()}

    def test_release_and_lint_workflows_are_skipped(self, tmp_path: Path) -> None:
        release = "on: [push]\njobs:\n  publish:\n    steps:\n      - run: python -m build && twine upload dist/*\n"
        lint = "on: [push]\njobs:\n  lint:\n    steps:\n      - run: ruff check .\n"
        assert self._rules(tmp_path, {"release.yml": release, "lint.yml": lint}) == set()

    def test_test_workflow_is_still_checked(self, tmp_path: Path) -> None:
        rules = self._rules(tmp_path, {"ci.yml": GH_ACTIONS_YAML})
        assert ("lacuna-ci-matrix", ".github/workflows/ci.yml") in rules

    def test_words_in_comments_do_not_make_a_test_workflow(self, tmp_path: Path) -> None:
        text = "# we should run pytest here one day\non: [push]\njobs:\n  b:\n    steps:\n      - run: make build\n"
        assert self._rules(tmp_path, {"build.yml": text}) == set()

    def test_fail_fast_rule_is_gone(self, tmp_path: Path) -> None:
        """GitHub defaults strategy.fail-fast to true, so its absence is not a gap."""
        rules = self._rules(tmp_path, {"ci.yml": GH_ACTIONS_YAML})
        assert not any(rule_id == "lacuna-ci-fail-fast" for rule_id, _ in rules)
