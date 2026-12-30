"""Tests for the local gate audit (task A4, rules LG-01 through LG-06).

Each rule has a fixture that must fire and a corrected copy that must stay
quiet. Fixtures are written from the patterns in the build spec, not copied
from application repositories.
"""

import json
from pathlib import Path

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
        assert findings[0].blocking is True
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
        assert findings[0].blocking is True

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

    def test_scan_exports_and_fails_on_local_gate_finding(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.scan import run_scan

        _write(tmp_path / "Makefile", "test:\n\tpytest -q | tail -5\n")
        assert run_scan(str(tmp_path)) == 1
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        local = [f for f in data["findings"] if f["rule_id"] == "LG-01"]
        assert len(local) == 1
        assert local[0]["blocking"] is True
        assert local[0]["location"].startswith("Makefile:")
