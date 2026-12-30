"""Tests for the local gate audit (task A4, rules LG-01 through LG-06).

Each rule has a fixture that must fire and a corrected copy that must stay
quiet. Fixtures are written from the patterns in the build spec, not copied
from application repositories.
"""

import json
from pathlib import Path

import pytest

from lacuna_mcp_server.models.finding_models import GapType
from lacuna_mcp_server.tools.local_gate_auditor import (
    _audit_local_gates,
    _clear_local_gate_findings,
    _local_gate_findings,
)


def _write(path: Path, text: str) -> None:
    """Write a fixture file, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _findings_by_rule(root: Path) -> dict[str, list]:
    """Run the audit and group findings by rule ID."""
    _clear_local_gate_findings()
    _audit_local_gates(str(root))
    grouped: dict[str, list] = {}
    for finding in _local_gate_findings.values():
        grouped.setdefault(finding.rule_id, []).append(finding)
    return grouped


class TestLG01PipeWithoutPipefail:
    def test_fires_on_pipe_to_tail(self, tmp_path: Path) -> None:
        _write(tmp_path / "Makefile", "test:\n\tpytest -q | tail -5\n")
        findings = _findings_by_rule(tmp_path).get("LG-01", [])
        assert len(findings) == 1
        # Advisory until full shell parsing lands (v1.0.1 gate fixes, item 6).
        assert findings[0].blocking is False
        assert findings[0].gap_type == GapType.MISCONFIGURED
        assert findings[0].location.startswith("Makefile:")

    def test_quiet_with_pipefail(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "Makefile",
            "SHELL := bash\n.SHELLFLAGS := -o pipefail -c\n\ntest:\n\tpytest -q | tail -5\n",
        )
        assert "LG-01" not in _findings_by_rule(tmp_path)

    def test_quiet_shell_script_with_set_pipefail(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "scripts" / "test.sh",
            "#!/usr/bin/env bash\nset -euo pipefail\npytest -q | tail -5\n",
        )
        assert "LG-01" not in _findings_by_rule(tmp_path)


class TestLG02SwallowedFailures:
    def test_fires_on_or_true(self, tmp_path: Path) -> None:
        _write(tmp_path / "Makefile", "lint:\n\truff check . || true\n")
        findings = _findings_by_rule(tmp_path).get("LG-02", [])
        assert len(findings) == 1
        assert findings[0].blocking is False

    def test_fires_on_dev_null(self, tmp_path: Path) -> None:
        _write(tmp_path / "scripts" / "test.sh", "#!/usr/bin/env bash\npytest -q > /dev/null\n")
        assert "LG-02" in _findings_by_rule(tmp_path)

    def test_quiet_on_plain_command(self, tmp_path: Path) -> None:
        _write(tmp_path / "Makefile", "lint:\n\truff check .\ntest:\n\tpytest -q\n")
        assert "LG-02" not in _findings_by_rule(tmp_path)


class TestLG03SkipInConnectionExcept:
    def test_fires_on_pytest_skip_in_except(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "tests" / "conftest.py",
            "import pytest\n"
            "from sqlalchemy import create_engine\n"
            "@pytest.fixture\n"
            "def db():\n"
            "    try:\n"
            "        engine = create_engine('postgresql://localhost/db')\n"
            "        engine.connect()\n"
            "    except Exception:\n"
            "        pytest.skip('database unavailable')\n",
        )
        findings = _findings_by_rule(tmp_path).get("LG-03", [])
        assert len(findings) == 1
        assert findings[0].blocking is False
        assert findings[0].location.startswith("tests/conftest.py:")

    def test_quiet_when_except_fails(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "tests" / "conftest.py",
            "import pytest\n"
            "@pytest.fixture\n"
            "def db():\n"
            "    try:\n"
            "        connect()\n"
            "    except Exception:\n"
            "        raise\n",
        )
        assert "LG-03" not in _findings_by_rule(tmp_path)


class TestLG04TestCountBaseline:
    def _tests(self, root: Path, count: int) -> None:
        body = "".join(f"def test_{i}():\n    assert True\n\n" for i in range(count))
        _write(root / "backend" / "tests" / "test_sample.py", body)

    def test_fires_when_baseline_below_eighty_percent(self, tmp_path: Path) -> None:
        self._tests(tmp_path, 10)
        _write(tmp_path / "scripts" / "TEST_BASELINE", "BACKEND_BASELINE=7\n")
        findings = _findings_by_rule(tmp_path).get("LG-04", [])
        assert len(findings) == 1
        assert findings[0].blocking is False

    def test_quiet_when_baseline_at_eighty_percent(self, tmp_path: Path) -> None:
        self._tests(tmp_path, 10)
        _write(tmp_path / "scripts" / "TEST_BASELINE", "BACKEND_BASELINE=8\n")
        assert "LG-04" not in _findings_by_rule(tmp_path)


class TestLG05SchemaFixture:
    def test_fires_on_function_scoped_schema_fixture(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "tests" / "conftest.py",
            "import pytest\n"
            "@pytest.fixture\n"
            "def db():\n"
            "    Base.metadata.drop_all(bind=engine)\n"
            "    Base.metadata.create_all(bind=engine)\n"
            "    yield\n",
        )
        findings = _findings_by_rule(tmp_path).get("LG-05", [])
        assert len(findings) == 1
        assert findings[0].blocking is False

    def test_quiet_on_session_scoped_schema_fixture(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "tests" / "conftest.py",
            "import pytest\n"
            "@pytest.fixture(scope='session')\n"
            "def db():\n"
            "    Base.metadata.create_all(bind=engine)\n"
            "    yield\n",
        )
        assert "LG-05" not in _findings_by_rule(tmp_path)


class TestLG06TsconfigStrict:
    def test_fires_when_strict_missing(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "frontend" / "tsconfig.json",
            json.dumps({"compilerOptions": {"target": "ES2020"}}),
        )
        findings = _findings_by_rule(tmp_path).get("LG-06", [])
        assert len(findings) == 1
        assert findings[0].blocking is False

    def test_quiet_when_strict_true(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "frontend" / "tsconfig.json",
            json.dumps({"compilerOptions": {"strict": True}}),
        )
        assert "LG-06" not in _findings_by_rule(tmp_path)

    def test_node_tsconfig_is_not_the_app_build(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "frontend" / "tsconfig.node.json",
            json.dumps({"compilerOptions": {"target": "ES2020"}}),
        )
        assert "LG-06" not in _findings_by_rule(tmp_path)


class TestLocalGateIntegration:
    def test_all_findings_are_misconfigured(self, tmp_path: Path) -> None:
        _write(tmp_path / "Makefile", "lint:\n\truff check . || true\n")
        findings = _findings_by_rule(tmp_path)
        assert findings
        for group in findings.values():
            for finding in group:
                assert finding.gap_type == GapType.MISCONFIGURED
                assert finding.category.value == "ci"
                assert finding.why
                assert finding.fix

    def test_full_audit_runs_local_gate_audit(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.tools.step_orchestrator import _execute_full_audit

        _write(tmp_path / "Makefile", "test:\n\tpytest -q | tail -5\n")
        _clear_local_gate_findings()
        _execute_full_audit(str(tmp_path))
        assert any(f.rule_id == "LG-01" for f in _local_gate_findings.values())

    def test_scan_exports_advisory_local_gate_finding(self, tmp_path: Path) -> None:
        """LG-01 is exported but advisory, so it does not fail the scan."""
        from lacuna_mcp_server.scan import run_scan

        _write(tmp_path / "Makefile", "test:\n\tpytest -q | tail -5\n")
        assert run_scan(str(tmp_path)) == 0
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        local = [f for f in data["findings"] if f["rule_id"] == "LG-01"]
        assert len(local) == 1
        assert local[0]["blocking"] is False
        assert local[0]["location"].startswith("Makefile:")


# ──────────────────────────────────────────────
# v1.0.1 gate fixes: shell parsing, skip list, workflows
# ──────────────────────────────────────────────

# Each case is the body of a shell script and whether LG-01 or LG-02 must
# fire. These are the review's ten gate lines plus the PIPESTATUS idiom.
_SHELL_CASES = [
    ("pytest || true", True),
    ("pytest || :", True),
    ("pytest || echo failed", True),
    ("pytest; true", True),
    ("set +e\npytest\nexit 0", True),
    ("# set -o pipefail\npytest | tee log", True),
    ("pytest \\\n  -q || true", True),
    ("command -v ruff >/dev/null || exit 1", False),
    ('echo "run pytest | see docs"', False),
    ("# pytest || true", False),
    ("pytest | tee log; exit ${PIPESTATUS[0]}", False),
]


class TestShellCommandParsing:
    @pytest.mark.parametrize(("body", "bad"), _SHELL_CASES)
    def test_gate_line_classification(self, tmp_path: Path, body: str, bad: bool) -> None:
        _write(tmp_path / "scripts" / "gate.sh", f"#!/usr/bin/env bash\n{body}\n")
        rules = _findings_by_rule(tmp_path)
        fired = "LG-01" in rules or "LG-02" in rules
        assert fired is bad, rules

    def test_or_exit_nonzero_on_test_command_is_clean(self, tmp_path: Path) -> None:
        _write(tmp_path / "scripts" / "gate.sh", "#!/usr/bin/env bash\npytest || exit 1\n")
        assert "LG-02" not in _findings_by_rule(tmp_path)

    def test_unbalanced_quote_does_not_crash(self, tmp_path: Path) -> None:
        _write(tmp_path / "scripts" / "gate.sh", "#!/usr/bin/env bash\necho \"oops\npytest || true\n")
        _findings_by_rule(tmp_path)  # must not raise


class TestSkipListIsRelative:
    def test_repo_inside_build_dir_is_scanned(self, tmp_path: Path) -> None:
        repo = tmp_path / "build" / "r"
        _write(repo / "Makefile", "lint:\n\truff check . || true\n")
        assert "LG-02" in _findings_by_rule(repo)

    def test_build_dir_inside_repo_is_still_skipped(self, tmp_path: Path) -> None:
        _write(tmp_path / "build" / "Makefile", "lint:\n\truff check . || true\n")
        assert "LG-02" not in _findings_by_rule(tmp_path)

    def test_files_checked_count_is_recorded(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.tools import local_gate_auditor

        _findings_by_rule(tmp_path)
        assert local_gate_auditor.files_checked() == 0
        _write(tmp_path / "Makefile", "test:\n\tpytest\n")
        _findings_by_rule(tmp_path)
        assert local_gate_auditor.files_checked() == 1


class TestWorkflowRunSteps:
    def test_run_or_true_in_workflow_is_reported(self, tmp_path: Path) -> None:
        _write(
            tmp_path / ".github" / "workflows" / "ci.yml",
            "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - run: pytest || true\n",
        )
        findings = _findings_by_rule(tmp_path).get("LG-02", [])
        assert len(findings) == 1
        assert findings[0].location == ".github/workflows/ci.yml:6"

    def test_block_scalar_run_is_checked(self, tmp_path: Path) -> None:
        _write(
            tmp_path / ".github" / "workflows" / "ci.yaml",
            "jobs:\n  t:\n    steps:\n      - name: tests\n        run: |\n"
            "          uv sync\n          pytest -q | tee log\n",
        )
        findings = _findings_by_rule(tmp_path).get("LG-01", [])
        assert [f.location for f in findings] == [".github/workflows/ci.yaml:7"]

    def test_continue_on_error_on_test_step_is_reported(self, tmp_path: Path) -> None:
        _write(
            tmp_path / ".github" / "workflows" / "ci.yml",
            "jobs:\n  t:\n    steps:\n      - name: tests\n        continue-on-error: true\n"
            "        run: pytest -q\n      - name: docs\n        continue-on-error: true\n"
            "        run: mkdocs build\n",
        )
        findings = _findings_by_rule(tmp_path).get("LG-02", [])
        assert [f.location for f in findings] == [".github/workflows/ci.yml:5"]

    def test_clean_workflow_has_no_findings(self, tmp_path: Path) -> None:
        _write(
            tmp_path / ".github" / "workflows" / "ci.yml",
            "jobs:\n  t:\n    steps:\n      - run: pytest -q\n      - run: echo 'pytest | docs'\n",
        )
        rules = _findings_by_rule(tmp_path)
        assert "LG-01" not in rules and "LG-02" not in rules



# ──────────────────────────────────────────────
# Behaviour tests for _enclosing_function (LCN-12 item 9)
# ──────────────────────────────────────────────


class TestEnclosingFunctionBehaviour:
    """_enclosing_function names the innermost function holding a line."""

    SOURCE = (
        "import os\n"  # 1
        "def outer():\n"  # 2
        "    x = 1\n"  # 3
        "    def inner():\n"  # 4
        "        return x\n"  # 5
        "    return inner\n"  # 6
        "async def later():\n"  # 7
        "    pass\n"  # 8
    )

    def _name(self, lineno: int) -> str:
        import ast

        from lacuna_mcp_server.tools.local_gate_auditor import _enclosing_function

        return _enclosing_function(ast.parse(self.SOURCE), lineno)

    def test_line_in_outer_function(self) -> None:
        assert self._name(3) == "outer"

    def test_innermost_function_wins(self) -> None:
        assert self._name(5) == "inner"

    def test_async_function(self) -> None:
        assert self._name(8) == "later"

    def test_module_level_line_is_empty(self) -> None:
        assert self._name(1) == ""
