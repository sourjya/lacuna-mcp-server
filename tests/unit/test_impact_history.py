"""Tests for the history scorer and `lacuna impact score` (LCN-18).

Spec: docs/research/impact-rating-learning-loop-spec.md, section 4.6, tests
T-50 and T-51 in section 6.1. Each test builds a small git repo in a
temporary folder with real commits; none touches the network.
"""

import json
import subprocess
from pathlib import Path

import pytest

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.impact.history import FIX_PATTERN, file_history, measure, score


def _git(root: Path, *args: str) -> None:
    """Run one git command in `root` with a fixed author."""
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def _commit(root: Path, path: str, subject: str) -> None:
    """Append a line to `path` and commit it with `subject`."""
    target = root / path
    with target.open("a") as handle:
        handle.write("x = 1\n")
    _git(root, "add", path)
    _git(root, "commit", "-q", "-m", subject)


def _repo(root: Path, plan: list[tuple[str, int, int]]) -> Path:
    """Build a repo from `(path, touches, fixes)`: `fixes` of the touches are fix commits."""
    _git(root, "init", "-q")
    for path, touches, fixes in plan:
        for i in range(touches):
            subject = f"Fix XSS in {path} #{i}" if i < fixes else f"Tidy {path} #{i}"
            _commit(root, path, subject)
    return root


# ──────────────────────────────────────────────
# T-50: rate, lift, catch, share
# ──────────────────────────────────────────────


def test_t50_rate_lift_catch(tmp_path: Path) -> None:
    root = _repo(tmp_path, [("a.py", 4, 2), ("b.py", 16, 13)])

    stats = file_history(root)
    assert stats["a.py"] == (4, 2)
    assert stats["b.py"] == (16, 13)

    result = measure(stats, ["a.py"], ["a.py", "b.py"])
    assert result["rate"] == 0.5
    assert round(result["lift"], 3) == 0.667
    assert round(result["catch"], 3) == 0.133
    assert result["share"] == 0.5


def test_t50_score_totals(tmp_path: Path) -> None:
    root = _repo(tmp_path, [("a.py", 4, 2), ("b.py", 16, 13)])

    result = score(root)

    assert result["usable"] is True
    assert result["files"] == 2
    assert result["touches"] == 20
    assert result["fixes"] == 15
    assert result["rate"] == 0.75


def test_merge_commits_are_not_counted(tmp_path: Path) -> None:
    """The window is `--no-merges`: a merge commit with a fix subject adds nothing."""
    root = _repo(tmp_path, [("a.py", 1, 0)])
    _git(root, "checkout", "-q", "-b", "side")
    _commit(root, "b.py", "Tidy b")
    _git(root, "checkout", "-q", "-")
    _commit(root, "a.py", "Tidy a again")
    _git(root, "merge", "-q", "--no-ff", "-m", "Merge security fix", "side")

    stats = file_history(root)

    assert stats == {"a.py": (2, 0), "b.py": (1, 0)}


def test_measure_of_empty_history_is_zero(tmp_path: Path) -> None:
    """No touches means no rate: the measures are 0, never a division error."""
    assert measure({}, ["a.py"], ["a.py"]) == {"rate": 0.0, "lift": 0.0, "catch": 0.0, "share": 1.0}


@pytest.mark.parametrize(
    "subject",
    [
        "Fix CVE-2024-1 in upload",
        "GHSA-xxxx: escape",
        "Prevent SQL injection",
        "add Permission check",
        "sanitize input",
    ],
)
def test_fix_pattern_matches(subject: str) -> None:
    assert FIX_PATTERN.search(subject)


@pytest.mark.parametrize("subject", ["Add securityheaders dep", "Tidy docs", "Bump version"])
def test_fix_pattern_rejects(subject: str) -> None:
    assert not FIX_PATTERN.search(subject)


# ──────────────────────────────────────────────
# T-51: not enough history
# ──────────────────────────────────────────────


def test_t51_not_enough_history_prints_and_exits_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path, [("a.py", 10, 7), ("b.py", 10, 7)])

    code = main(["impact", "score", str(root)])

    assert code == 0
    assert "not enough history" in capsys.readouterr().out


def test_t51_not_enough_history_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path, [("a.py", 10, 7), ("b.py", 10, 7)])

    code = main(["impact", "score", str(root), "--json"])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"usable": False}


def test_score_json_when_usable(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path, [("a.py", 4, 2), ("b.py", 16, 13)])

    code = main(["impact", "score", str(root), "--json"])

    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["usable"] is True
    assert data["fixes"] == 15


def test_score_outside_git_is_not_enough_history(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n")
    assert score(tmp_path) == {"usable": False}


# ──────────────────────────────────────────────
# Phase 1 (LCN-19): per-level and per-rule sets (spec 4.6 "Reported sets")
# ──────────────────────────────────────────────


def test_score_reports_level_and_rule_sets(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    (tmp_path / "pay.py").write_text("import stripe\n")
    _git(tmp_path, "add", "pay.py")
    _git(tmp_path, "commit", "-q", "-m", "Add pay")
    root = _repo(tmp_path, [("pay.py", 4, 3), ("b.py", 16, 12)])
    stats = file_history(root)
    expected = measure(stats, ["pay.py"], ["b.py", "pay.py"])

    result = score(root)

    assert result["usable"] is True
    assert result["level5"] == expected
    assert result["level45"] == expected
    assert result["rules"]["moves-money"] == expected
    assert result["rules"]["saves-data"] == measure(stats, [], ["b.py", "pay.py"])
