"""Tests for the repository .gitignore rules on the `.lacuna/` folder.

`.lacuna/` holds both per-run output (findings, runs, index) and team
artifacts that belong in git (impact.json, baseline.json). These tests ask
git itself which paths it ignores, so they follow the real matching rules
instead of re-implementing them.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def _is_ignored(relative_path: str) -> bool:
    """Return True when git would ignore the path under the repo root.

    Uses `--no-index` so the answer depends only on ignore rules, not on
    whether the path is already tracked or exists on disk.
    """
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", relative_path],
        cwd=REPO_ROOT,
        check=False,
    )
    return result.returncode == 0


@pytest.mark.parametrize("path", [".lacuna/impact.json", ".lacuna/baseline.json"])
def test_team_artifacts_are_not_ignored(path: str) -> None:
    """impact.json and baseline.json are shared by the team, so git keeps them."""
    assert not _is_ignored(path)


@pytest.mark.parametrize("path", [".lacuna/findings.json", ".lacuna/index.json", ".lacuna/runs/run-1.json"])
def test_run_output_stays_ignored(path: str) -> None:
    """Per-run output is regenerated on every scan, so git still ignores it."""
    assert _is_ignored(path)
