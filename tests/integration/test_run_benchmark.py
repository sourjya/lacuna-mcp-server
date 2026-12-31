"""Tests for scripts/run_benchmark.sh against local repos (LCN-18).

The real benchmark clones nine repos from GitHub (spec 6.2). These tests
point the script at small local git repos instead, so the harness itself
(clone, checkout of the pinned commit, scoring, totals, RESULT line) is
checked without the network.
"""

import json
import subprocess
import sys
from pathlib import Path

from lacuna_mcp_server.impact import rate

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_benchmark.sh"


def _git(root: Path, *args: str) -> str:
    """Run one git command in `root` with a fixed author; return stdout."""
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _make_repo(root: Path, fixes: int) -> str:
    """A repo with `fixes` fix commits on app.py; returns the HEAD commit id."""
    root.mkdir()
    _git(root, "init", "-q")
    for i in range(fixes):
        with (root / "app.py").open("a") as handle:
            handle.write("x = 1\n")
        _git(root, "add", "app.py")
        _git(root, "commit", "-q", "-m", f"Fix XSS #{i}")
    return _git(root, "rev-parse", "HEAD")


def _run(tmp_path: Path, repos: list[dict[str, str]]) -> subprocess.CompletedProcess[str]:
    """Write a repos file and run the script on it with this interpreter."""
    repos_json = tmp_path / "repos.json"
    repos_json.write_text(json.dumps({"repos": repos}))
    return subprocess.run(
        ["bash", str(SCRIPT), str(repos_json)],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "PYTHON": sys.executable, "TMPDIR": str(tmp_path)},
        timeout=120,
    )


def test_benchmark_reports_totals_and_passes(tmp_path: Path) -> None:
    usable = _make_repo(tmp_path / "usable", 16)
    short = _make_repo(tmp_path / "short", 3)

    proc = _run(
        tmp_path,
        [
            {"name": "usable", "url": str(tmp_path / "usable"), "commit": usable},
            {"name": "short", "url": str(tmp_path / "short"), "commit": short},
        ],
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "short           not enough history" in proc.stdout
    assert "TOTAL scored=2 usable=1 files=1 touches=16 fixes=16 rate=1.0000" in proc.stdout
    assert proc.stdout.rstrip().endswith("RESULT: PASS")
    # The temp clone folder is removed on exit.
    assert not list(tmp_path.glob("lacuna-bench-*"))


def test_benchmark_fails_on_a_bad_commit(tmp_path: Path) -> None:
    _make_repo(tmp_path / "repo", 1)

    proc = _run(tmp_path, [{"name": "repo", "url": str(tmp_path / "repo"), "commit": "0" * 40}])

    assert proc.returncode == 1
    assert proc.stdout.rstrip().endswith("RESULT: FAIL")


# ──────────────────────────────────────────────
# Phase 1 gates A1, A4, A8 and the baseline (LCN-19, spec 6.2, 6.3)
# ──────────────────────────────────────────────


def _make_level5_repo(root: Path, fixes: int) -> str:
    """A repo whose only source file imports stripe (level 5), with `fixes` fix commits."""
    root.mkdir()
    _git(root, "init", "-q")
    (root / "pay.py").write_text("import stripe\n")
    for i in range(fixes):
        with (root / "pay.py").open("a") as handle:
            handle.write("x = 1\n")
        _git(root, "add", "pay.py")
        _git(root, "commit", "-q", "-m", f"Fix XSS #{i}")
    return _git(root, "rev-parse", "HEAD")


def test_benchmark_checks_phase1_gates(tmp_path: Path) -> None:
    usable = _make_repo(tmp_path / "usable", 16)
    proc = _run(tmp_path, [{"name": "usable", "url": str(tmp_path / "usable"), "commit": usable}])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "A1=pass A4=pass A8=pass" in proc.stdout
    assert "gate failures: none" in proc.stdout
    assert "S1 median level5 lift=" in proc.stdout


def test_benchmark_fails_when_too_many_files_are_level_5(tmp_path: Path) -> None:
    commit = _make_level5_repo(tmp_path / "pay", 16)
    proc = _run(tmp_path, [{"name": "pay", "url": str(tmp_path / "pay"), "commit": commit}])
    assert proc.returncode == 1
    assert "A8=FAIL" in proc.stdout
    assert "gate failures: A8:pay" in proc.stdout
    assert proc.stdout.rstrip().endswith("RESULT: FAIL")


def test_benchmark_writes_baseline_when_asked(tmp_path: Path) -> None:
    usable = _make_repo(tmp_path / "usable", 16)
    repos_json = tmp_path / "repos.json"
    repos_json.write_text(
        json.dumps({"repos": [{"name": "usable", "url": str(tmp_path / "usable"), "commit": usable}]})
    )
    out = tmp_path / "baseline.json"
    proc = subprocess.run(
        ["bash", str(SCRIPT), str(repos_json)],
        capture_output=True,
        text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHON": sys.executable,
            "TMPDIR": str(tmp_path),
            "WRITE_BASELINE": "1",
            "BASELINE_OUT": str(out),
        },
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    doc = json.loads(out.read_text())
    # The baseline records the reach setting it was made with (LCN-20, gate A5).
    assert doc["reach_enabled"] is rate.REACH_ENABLED
    assert doc["repos"]["usable"]["commit"] == usable
    assert set(doc["repos"]["usable"]["level5"]) == {"lift", "catch", "share"}
    assert set(doc["median"]["level45"]) == {"lift", "catch", "share"}
