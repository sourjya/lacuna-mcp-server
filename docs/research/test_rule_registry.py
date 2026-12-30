"""The rule registry, the detectors and the pillar page must agree.

A rule added to the code without a registry entry would have no pillar and would be
missing from docs/guide/pillars.md. These tests make that a failure.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from lacuna_mcp_server.models.finding_models import GapType
from lacuna_mcp_server.tools.local_gate_auditor import LOCAL_GATE_RULES

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "lacuna_mcp_server"
DATA = json.loads((PACKAGE / "rules" / "registry.json").read_text(encoding="utf-8"))
RULES = {rule["id"]: rule for rule in DATA["rules"]}

# Default rule IDs for callers that name no rule, plus the package name itself.
NOT_RULES = {"lacuna-ci-config", "lacuna-deep-check", "lacuna-mcp-server"}


def _ids_in_code() -> set[str]:
    """Collect every rule ID used in detector code and Semgrep rule files."""
    found: set[str] = set(LOCAL_GATE_RULES)
    for path in PACKAGE.rglob("*.py"):
        found |= set(re.findall(r'"(lacuna-[a-z0-9-]+)"', path.read_text(encoding="utf-8")))
    for path in (PACKAGE / "rules").glob("*.yml"):
        found |= set(re.findall(r"^\s*- id: (\S+)", path.read_text(encoding="utf-8"), re.MULTILINE))
    return found - NOT_RULES


def test_every_rule_in_code_is_registered() -> None:
    assert _ids_in_code() - set(RULES) == set()


def test_every_live_registry_rule_exists_in_code() -> None:
    live = {rule_id for rule_id, rule in RULES.items() if rule["status"] != "planned"}
    assert live - _ids_in_code() == set()


def test_every_rule_has_a_known_pillar_and_gap_type() -> None:
    gap_types = {gap.value for gap in GapType}
    for rule_id, rule in RULES.items():
        assert rule["pillars"] and set(rule["pillars"]) <= set(DATA["pillars"]), rule_id
        assert rule["gap_type"] in gap_types, rule_id


def test_blocking_flags_match_the_gate_rules() -> None:
    blocking = {rule_id for rule_id, rule in RULES.items() if rule["blocking"]}
    assert blocking == {rule_id for rule_id, rule in LOCAL_GATE_RULES.items() if rule["blocking"]}


def test_pillar_page_is_current() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "render_pillars.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout
