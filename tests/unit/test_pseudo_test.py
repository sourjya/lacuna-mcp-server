"""Tests for `lacuna pseudo-test`, the opt-in pseudo-tested check (LCN-14).

The fixture is a tiny git repo with two functions, each covered by one test:
- `weak()` is covered by a test with no assertion, so emptying its body
  fails nothing: it must be reported as pseudo-tested.
- `strong()` is covered by a test that asserts its result: not reported.

coverage.json is written by hand in the coverage.py `--show-contexts`
format, so the tests need no coverage run; the per-function pytest runs
are real subprocesses.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
from pathlib import Path

import pytest

from lacuna_mcp_server import pseudo_test
from lacuna_mcp_server.cli import main

SOURCE = '''"""Fixture module."""


def weak(x: int) -> int:
    """Covered, never asserted."""
    return x * 2


def strong(x: int) -> int:
    """Covered and asserted."""
    return x + 1
'''

TESTS = """from pkg.mod import strong, weak


def test_weak():
    weak(3)


def test_strong():
    assert strong(1) == 2
"""


def _git(repo: Path, *args: str) -> None:
    """Run git in repo with a fixed identity."""
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _coverage(weak_ctx: list[str], strong_ctx: list[str]) -> dict:
    """Return a coverage.py JSON document with contexts for pkg/mod.py body lines."""
    return {
        "files": {
            "pkg/mod.py": {
                "contexts": {
                    "6": weak_ctx,
                    "11": strong_ctx,
                }
            }
        }
    }


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A committed repo with coverage contexts for weak() and strong()."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "mod.py").write_text(SOURCE)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_mod.py").write_text(TESTS)
    (tmp_path / ".gitignore").write_text(".lacuna/\n__pycache__/\ncoverage.json\n")
    cov = _coverage(["tests/test_mod.py::test_weak|run"], ["tests/test_mod.py::test_strong|run"])
    (tmp_path / "coverage.json").write_text(json.dumps(cov))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def _mod(repo: Path) -> str:
    return (repo / "pkg" / "mod.py").read_text()


class TestDetection:
    def test_unasserted_function_is_reported_and_asserted_one_is_not(self, repo: Path, capsys) -> None:
        code = main(["pseudo-test", str(repo), "--all"])
        out = capsys.readouterr().out
        assert code == 0
        assert "lacuna-pseudo-tested weak pkg/mod.py:4" in out
        assert "weak" in out and "strong()" not in out
        assert "why:" in out and "fix:" in out
        assert _mod(repo) == SOURCE

    def test_changed_only_by_default(self, repo: Path, capsys) -> None:
        # Change strong() only in a new commit: weak() is out of scope.
        (repo / "pkg" / "mod.py").write_text(SOURCE.replace("x + 1", "1 + x"))
        _git(repo, "commit", "-qam", "edit strong")
        main(["pseudo-test", str(repo)])
        out = capsys.readouterr().out
        assert "lacuna-pseudo-tested" not in out
        assert "1 function(s) checked" in out

    def test_dry_run_lists_without_editing(self, repo: Path, capsys, monkeypatch) -> None:
        monkeypatch.setattr(pseudo_test, "run_tests", lambda *a, **k: pytest.fail("dry run ran tests"))
        assert main(["pseudo-test", str(repo), "--all", "--dry-run"]) == 0
        out = capsys.readouterr().out
        assert "pkg/mod.py::weak" in out and "tests/test_mod.py::test_weak" in out
        assert _mod(repo) == SOURCE


class TestRefusals:
    def test_dirty_tree_is_refused(self, repo: Path, capsys) -> None:
        (repo / "pkg" / "mod.py").write_text(SOURCE + "\n# local edit\n")
        assert main(["pseudo-test", str(repo), "--all"]) == 2
        assert "clean" in capsys.readouterr().err
        assert _mod(repo).endswith("# local edit\n")

    def test_missing_contexts_stops(self, repo: Path, capsys) -> None:
        (repo / "coverage.json").write_text(json.dumps(_coverage([""], [""])))
        assert main(["pseudo-test", str(repo), "--all"]) == 2
        assert "--cov-context=test" in capsys.readouterr().err

    def test_missing_coverage_file_stops(self, repo: Path, capsys) -> None:
        (repo / "coverage.json").unlink()
        assert main(["pseudo-test", str(repo), "--all"]) == 2
        assert "--cov-context=test" in capsys.readouterr().err


class TestRestore:
    def test_restored_after_a_failing_run(self, repo: Path, capsys) -> None:
        # strong() makes its test fail when emptied; the file must come back.
        main(["pseudo-test", str(repo), "--all"])
        assert _mod(repo) == SOURCE
        assert not (repo / ".lacuna" / "pseudo-test-backup").exists()

    def test_timeout_is_not_reported_and_file_restored(self, repo: Path, capsys) -> None:
        (repo / "tests" / "test_mod.py").write_text(TESTS.replace("    weak(3)", "    import time\n    time.sleep(30)"))
        _git(repo, "commit", "-qam", "slow test")
        main(["pseudo-test", str(repo), "--all", "--timeout", "1"])
        out = capsys.readouterr().out
        assert "timeout" in out
        assert "lacuna-pseudo-tested weak" not in out
        assert _mod(repo) == SOURCE

    def test_restored_after_keyboard_interrupt(self, repo: Path, capsys, monkeypatch) -> None:
        def interrupt(*_a, **_k):
            assert _mod(repo) != SOURCE  # the body really was emptied
            raise KeyboardInterrupt

        monkeypatch.setattr(pseudo_test, "run_tests", interrupt)
        assert main(["pseudo-test", str(repo), "--all"]) == 130
        assert _mod(repo) == SOURCE

    def test_restored_after_sigterm(self, repo: Path, capsys, monkeypatch) -> None:
        def terminate(*_a, **_k):
            os.kill(os.getpid(), signal.SIGTERM)
            return "pass"

        monkeypatch.setattr(pseudo_test, "run_tests", terminate)
        assert main(["pseudo-test", str(repo), "--all"]) == 130
        assert _mod(repo) == SOURCE
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL

    def test_leftover_backup_from_a_crash_is_restored_first(self, repo: Path, capsys) -> None:
        backup = repo / ".lacuna" / "pseudo-test-backup" / "pkg" / "mod.py"
        backup.parent.mkdir(parents=True)
        backup.write_text(SOURCE)
        (repo / "pkg" / "mod.py").write_text(SOURCE.replace("return x * 2", "return None"))
        main(["pseudo-test", str(repo), "--all", "--dry-run"])
        assert _mod(repo) == SOURCE
        assert "restored" in capsys.readouterr().err
        assert not backup.exists()

    def test_hash_mismatch_after_restore_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "f.py"
        path.write_text("a = 1\n")
        guard = pseudo_test.SourceGuard(path, tmp_path / "bk" / "f.py")
        with pytest.raises(RuntimeError, match="hash"):
            with guard:
                guard.original = b"tampered"  # simulate a restore writing wrong bytes
