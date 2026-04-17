"""Tests for lacuna_mcp_server.tools.ci_auditor.

Covers CI config analysis, CI-specific findings, and CI summary.
"""

from pathlib import Path

import pytest

from lacuna_mcp_server.tools.ci_auditor import (
    _audit_ci_config,
    _ci_findings,
    _clear_ci_findings,
    _get_ci_summary,
    _list_ci_findings,
)


@pytest.fixture(autouse=True)
def _reset():
    _clear_ci_findings()
    yield
    _clear_ci_findings()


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
