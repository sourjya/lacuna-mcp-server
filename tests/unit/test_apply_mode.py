"""Tests for lacuna_mcp_server.tools.apply_mode.

Covers apply mode tools that write test files within authorized scope.
Apply mode requires audit_mode == APPLY and shows a plan before executing.
"""

from pathlib import Path

from lacuna_mcp_server.tools.apply_mode import (
    _apply_test_skeleton,
    _get_apply_plan,
)
from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings
from lacuna_mcp_server.tools.project_context import _set_project_context
from lacuna_mcp_server.tools.scoring_engine import _score_all_findings


def _seed_apply(tmp_path: Path) -> str:
    """Set up apply mode context and return a finding ID."""
    _set_project_context(
        languages=["Python"],
        test_runners=["pytest"],
        audit_mode="apply",
        repo_root=str(tmp_path),
    )
    _add_finding(
        "unit", "No test for auth.py", "Missing unit test",
        "missing", risk=4, evidence_files=["src/auth.py"],
    )
    _score_all_findings()
    return list(_findings.keys())[0]


# ──────────────────────────────────────────────
# get_apply_plan
# ──────────────────────────────────────────────


class TestGetApplyPlan:
    """Tests for _get_apply_plan() - shows what will be written before executing."""

    def test_returns_plan(self, tmp_path: Path) -> None:
        fid = _seed_apply(tmp_path)
        result = _get_apply_plan(fid)
        assert isinstance(result, str)
        assert "plan" in result.lower() or "write" in result.lower()

    def test_shows_target_path(self, tmp_path: Path) -> None:
        """Plan should show the file path that will be created."""
        fid = _seed_apply(tmp_path)
        result = _get_apply_plan(fid)
        assert "test_auth" in result

    def test_unknown_finding_returns_error(self) -> None:
        _set_project_context(audit_mode="apply")
        result = _get_apply_plan("TG-999")
        assert "not found" in result.lower()

    def test_rejects_review_mode(self, tmp_path: Path) -> None:
        """Should refuse to plan when audit_mode is review."""
        _set_project_context(audit_mode="review")
        _add_finding("unit", "t", "s", "missing")
        fid = list(_findings.keys())[0]
        result = _get_apply_plan(fid)
        assert "review" in result.lower() or "not allowed" in result.lower()


# ──────────────────────────────────────────────
# apply_test_skeleton
# ──────────────────────────────────────────────


class TestApplyTestSkeleton:
    """Tests for _apply_test_skeleton() - writes test files within scope."""

    def test_creates_test_file(self, tmp_path: Path) -> None:
        """Should create a test file in the repo root."""
        fid = _seed_apply(tmp_path)
        result = _apply_test_skeleton(fid)
        assert isinstance(result, str)
        # Should have created a file
        test_files = list(tmp_path.rglob("test_auth*"))
        assert len(test_files) >= 1

    def test_file_contains_test_function(self, tmp_path: Path) -> None:
        """Written file should contain a test function."""
        fid = _seed_apply(tmp_path)
        _apply_test_skeleton(fid)
        test_file = list(tmp_path.rglob("test_auth*"))[0]
        content = test_file.read_text()
        assert "def test_" in content

    def test_rejects_review_mode(self, tmp_path: Path) -> None:
        """Should refuse to write when audit_mode is review."""
        _set_project_context(audit_mode="review", repo_root=str(tmp_path))
        _add_finding("unit", "t", "s", "missing")
        fid = list(_findings.keys())[0]
        result = _apply_test_skeleton(fid)
        assert "not allowed" in result.lower() or "review" in result.lower()

    def test_unknown_finding_returns_error(self) -> None:
        _set_project_context(audit_mode="apply")
        result = _apply_test_skeleton("TG-999")
        assert "not found" in result.lower()

    def test_returns_confirmation_with_path(self, tmp_path: Path) -> None:
        """Should return the path of the created file."""
        fid = _seed_apply(tmp_path)
        result = _apply_test_skeleton(fid)
        assert "test_auth" in result


# ──────────────────────────────────────────────
# Security: no clobbering, no code injection
# ──────────────────────────────────────────────


class TestApplySkeletonSafety:
    """Regression tests for the apply_test_skeleton security findings."""

    def test_does_not_overwrite_existing_file(self, tmp_path: Path) -> None:
        """An existing user test file is never clobbered (finding 1)."""
        fid = _seed_apply(tmp_path)
        existing = tmp_path / "tests" / "test_auth.py"
        existing.parent.mkdir(parents=True)
        existing.write_text("# user's own tests\n")
        result = _apply_test_skeleton(fid)
        assert "already exists" in result.lower()
        assert existing.read_text() == "# user's own tests\n"

    def test_second_finding_with_same_stem_does_not_overwrite(self, tmp_path: Path) -> None:
        """Two sources sharing a stem must not overwrite each other."""
        fid = _seed_apply(tmp_path)
        _apply_test_skeleton(fid)
        first = (tmp_path / "tests" / "test_auth.py").read_text()
        _add_finding("unit", "No test for lib/auth.py", "s", "missing",
                     evidence_files=["lib/auth.py"])
        fid2 = list(_findings.keys())[-1]
        result = _apply_test_skeleton(fid2)
        assert "already exists" in result.lower()
        assert (tmp_path / "tests" / "test_auth.py").read_text() == first

    def test_injected_title_and_action_stay_inert(self, tmp_path: Path) -> None:
        """Newlines in finding text cannot break out into code (finding 2)."""
        import ast

        _set_project_context(audit_mode="apply", repo_root=str(tmp_path))
        payload = '"""\nimport os; os.system(\'echo pwned\')\n'
        _add_finding("unit", "t" + payload, "s", "missing",
                     recommended_action="x" + payload, evidence_files=["src/auth.py"])
        fid = list(_findings.keys())[-1]
        _apply_test_skeleton(fid)
        content = (tmp_path / "tests" / "test_auth.py").read_text()
        tree = ast.parse(content)
        # Only the docstring and test functions; no import or call at top level.
        assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree))
        top = [type(n).__name__ for n in tree.body]
        assert set(top) <= {"Expr", "FunctionDef"}

    def test_non_identifier_stem_is_refused(self, tmp_path: Path) -> None:
        """A source stem that is not a Python identifier is refused."""
        _set_project_context(audit_mode="apply", repo_root=str(tmp_path))
        _add_finding("unit", "t", "s", "missing",
                     evidence_files=["src/bad name(x).py"])
        fid = list(_findings.keys())[-1]
        result = _apply_test_skeleton(fid)
        assert "identifier" in result.lower()
        assert not (tmp_path / "tests").exists()

    def test_generator_collapses_every_line_break(self) -> None:
        """\\r, \\f and U+2028 also end a comment line; none may survive."""
        import ast

        from lacuna_mcp_server.utils.test_skeleton import generate_test_skeleton

        for brk in ("\r", "\f", " ", "\r\n"):
            code = generate_test_skeleton(
                source_path="src/auth.py",
                recommended_action=f"x{brk}import os{brk}os.system('pwned')",
            )
            tree = ast.parse(code)
            assert not any(isinstance(n, ast.Import) for n in ast.walk(tree)), repr(brk)
