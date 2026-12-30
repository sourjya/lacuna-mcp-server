"""Tests for per-finding R-QPS pillars (LCN-10 step 2, ADR-001).

v1 put four mostly empty tags (`rqps`) on every finding. v2 replaces them
with one `pillars` list, filled from the rule registry, and raises the
findings schema to 2.0.
"""

import json
from pathlib import Path

from lacuna_mcp_server.models.finding_models import Finding, FindingCategory, GapType
from lacuna_mcp_server.scan import SCHEMA_VERSION, run_scan
from lacuna_mcp_server.utils.finding_store import FindingStore


def _store_finding(rule_id: str) -> Finding:
    """Add one finding for rule_id through the shared store and return it."""
    store = FindingStore("TG")
    fid = store.add("unit", "t", "s", "missing", rule_id=rule_id, evidence_files=["src/app.py"])
    finding = store.get(fid)
    assert finding is not None
    return finding


class TestPillarsFromRegistry:
    def test_rule_gets_its_registry_pillars(self) -> None:
        assert _store_finding("lacuna-unmapped-source").pillars == ["R"]

    def test_gate_rule_is_trust(self) -> None:
        assert _store_finding("LG-01").pillars == ["T"]

    def test_multi_pillar_rule_keeps_registry_order(self) -> None:
        assert _store_finding("lacuna-no-assertion").pillars == ["T", "R"]

    def test_unknown_rule_has_no_pillars(self) -> None:
        assert _store_finding("not-a-rule").pillars == []

    def test_finding_has_no_v1_rqps_tags(self) -> None:
        finding = Finding(id="TG-001", category=FindingCategory.UNIT, title="t", summary="s", gap_type=GapType.MISSING)
        assert "rqps" not in finding.model_dump()
        assert finding.pillars == []


class TestFindingsSchemaTwo:
    def test_schema_version_is_two(self) -> None:
        assert SCHEMA_VERSION == "2.0"

    def test_scan_writes_pillars_on_every_finding(self, tmp_path: Path) -> None:
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "app.py").write_text("def main():\n    return 1\n")
        (tmp_path / "tests").mkdir()
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")
        assert run_scan(str(tmp_path)) == 0
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        assert data["schema_version"] == "2.0"
        assert data["findings"]
        for finding in data["findings"]:
            assert "rqps" not in finding
            assert isinstance(finding["pillars"], list)
        unmapped = [f for f in data["findings"] if f["rule_id"] == "lacuna-unmapped-source"]
        assert unmapped and unmapped[0]["pillars"] == ["R"]
