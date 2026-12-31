"""SARIF 2.1.0 output for `lacuna scan --format sarif` (LCN-13).

SARIF (Static Analysis Results Interchange Format) is the JSON format that
GitHub code scanning and most CI dashboards read. This module turns the
scan's findings into one SARIF run so a pipeline can upload it as is.

Architecture role: scan.run_scan calls build_sarif() after scoping and
filtering, exactly where it would print the JSON findings document. Rule
metadata (name, why, fix) comes from rules/registry.json when the rule is
registered there; otherwise from the finding itself, so CI and local gate
rules (LG-, CI-) still get a rule entry.

Design notes:
- The lacuna fingerprint goes in `partialFingerprints["lacuna/v1"]`, so a
  SARIF consumer tracks a finding across runs the same way the baseline does.
- Level: a blocking tool finding is "error"; tiers NOW and NEXT are
  "warning"; everything else is "note". SARIF has no tier concept.
- Rules and results are sorted, so two scans of one tree give one output.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

from lacuna_mcp_server.models.finding_models import Finding

SARIF_VERSION = "2.1.0"
# Official schema location for SARIF 2.1.0 (OASIS standard).
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
TOOL_NAME = "lacuna"
# Fingerprint key name; versioned so a future fingerprint change can add v2.
FINGERPRINT_KEY = "lacuna/v1"
_REGISTRY_PATH = Path(__file__).parent / "rules" / "registry.json"


def _registry() -> dict[str, dict]:
    """Return registry rules keyed by rule ID (read on each call; the file is small)."""
    return {rule["id"]: rule for rule in json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))["rules"]}


def _level(finding: Finding) -> str:
    """Map a finding to a SARIF level (error, warning or note); see module notes."""
    if finding.blocking and finding.source == "tool":
        return "error"
    if finding.tier in {"NOW", "NEXT"}:
        return "warning"
    return "note"


def _split_location(location: str) -> tuple[str, int]:
    """Split a contract location `path:line` into (path, line); line defaults to 1."""
    path, sep, line = location.rpartition(":")
    if sep and line.isdigit():
        return path, max(int(line), 1)
    return location, 1


def build_sarif(
    findings: Sequence[Finding],
    location_of,
    fingerprint_of,
) -> dict[str, object]:
    """Build a SARIF 2.1.0 log with one run for the given findings.

    Args:
        findings: Findings to report (already scoped and filtered).
        location_of: Callable giving a finding's repo-relative `path:line`
            (scan._location bound to the repo root), so SARIF and hints agree.
        fingerprint_of: Callable giving a finding's lacuna fingerprint.

    Returns:
        A dict ready for json.dumps.
    """
    registry = _registry()
    rules: dict[str, dict[str, object]] = {}
    results: list[dict[str, object]] = []
    for finding in findings:
        meta = registry.get(finding.rule_id, {})
        rules.setdefault(
            finding.rule_id,
            {
                "id": finding.rule_id,
                "name": meta.get("name") or finding.title,
                "shortDescription": {"text": meta.get("name") or finding.title},
                "fullDescription": {"text": meta.get("why") or finding.why},
                "help": {"text": f"fix: {meta.get('fix') or finding.fix}"},
            },
        )
        path, line = _split_location(location_of(finding))
        result: dict[str, object] = {
            "ruleId": finding.rule_id,
            "level": _level(finding),
            "message": {"text": f"{finding.why} Fix: {finding.fix}"},
            "partialFingerprints": {FINGERPRINT_KEY: fingerprint_of(finding)},
            "properties": {"gap_type": finding.gap_type.value, "tier": finding.tier},
        }
        if path:
            result["locations"] = [
                {"physicalLocation": {"artifactLocation": {"uri": path}, "region": {"startLine": line}}}
            ]
        results.append(result)
    results.sort(key=lambda r: (str(r["ruleId"]), str(r["partialFingerprints"])))
    return {
        "$schema": SARIF_SCHEMA,
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {"driver": {"name": TOOL_NAME, "rules": [rules[k] for k in sorted(rules)]}},
                "results": results,
            }
        ],
    }
