"""Reusable finding store for modules that produce Finding objects.

Encapsulates the dict storage, ID generation, CRUD, and clear pattern
that was previously copy-pasted across gap_detector, deep_checks, and
ci_auditor. Each module instantiates its own FindingStore with a
unique ID prefix.

See also: code-review-2026-04-17.md finding F-02
"""

from __future__ import annotations

import json
from pathlib import Path

from lacuna_mcp_server.models.finding_models import (
    Confidence,
    Evidence,
    Finding,
    FindingCategory,
    GapType,
)
from lacuna_mcp_server.utils.fingerprint import compute_fingerprint
from lacuna_mcp_server.utils.id_generator import SequentialIdGenerator

# Rules by ID, from the rule registry (the one source of rule data, ADR-001).
# Gives each finding its R-QPS v2 pillars, so they cannot drift from the docs,
# and gives v2 checks their why/fix text. Read once at import; an unknown rule
# ID (manual add_finding) gets no pillars.
_RULES: dict[str, dict] = {
    rule["id"]: rule
    for rule in json.loads(
        (Path(__file__).resolve().parent.parent / "rules" / "registry.json").read_text(encoding="utf-8")
    )["rules"]
}


class FindingStore:
    """Thread-safe-ish store for Finding objects with sequential IDs.

    Each instance owns its own dict and ID generator. Modules that
    produce findings (gap_detector, deep_checks, ci_auditor) each
    instantiate one with a unique prefix.

    Collaborators:
    - SequentialIdGenerator for ID generation
    - Finding model from models/finding_models.py
    - state_collector reads .count for phase completion detection
    """

    def __init__(self, prefix: str) -> None:
        self._id_gen = SequentialIdGenerator(prefix)
        self._findings: dict[str, Finding] = {}

    @property
    def findings(self) -> dict[str, Finding]:
        """Direct access to the findings dict. Read-only intent."""
        return self._findings

    @property
    def count(self) -> int:
        """Number of findings in the store."""
        return len(self._findings)

    def add(
        self,
        category: str,
        title: str,
        summary: str,
        gap_type: str,
        risk: int = 1,
        confidence: str = "medium",
        recommended_action: str = "",
        evidence_files: list[str] | None = None,
        rule_id: str = "unknown",
        why: str = "",
        fix: str = "",
        symbol: str = "",
        blocking: bool = False,
        source: str = "tool",
        line: int | None = None,
    ) -> str:
        """Create a Finding and store it.

        The fingerprint is computed here, at the one place every detector
        passes through, from the rule ID, the first evidence file and the
        symbol/test name. Detectors must pass rule_id, why and fix; the
        fallbacks keep older callers (manual add_finding, tests) valid
        while guaranteeing no exported finding has an empty hint.

        Args:
            category: FindingCategory value string.
            title: Short title.
            summary: Detailed description.
            gap_type: GapType value string.
            risk: Risk score 1-5.
            confidence: Confidence level string.
            recommended_action: Suggested fix.
            evidence_files: Supporting file paths. The first is the
                fingerprint path and the location.
            rule_id: Stable rule identifier for fingerprints and hints.
            why: One-line reason this finding matters.
            fix: Concrete command or code pattern that fixes it.
            symbol: Symbol or test name for rules that target one.
            blocking: True only for deterministic high-confidence rules.
            source: "tool" or "model"; model findings never block.
            line: 1-based line number for the location, if known.

        Returns:
            The generated finding ID.
        """
        fid = self._id_gen.next()
        files = evidence_files or []
        path = files[0] if files else ""
        why_text = why.strip() or summary.strip() or "No rationale provided."
        fix_text = fix.strip() or recommended_action.strip() or "Investigate and remediate this finding."
        location = f"{path}:{line or 1}" if path else ""
        self._findings[fid] = Finding(
            id=fid,
            category=FindingCategory(category),
            title=title,
            summary=summary,
            gap_type=GapType(gap_type),
            risk=risk,
            confidence=Confidence(confidence),
            recommended_action=recommended_action,
            evidence=Evidence(files=files),
            pillars=list(_RULES.get(rule_id, {}).get("pillars", [])),
            rule_id=rule_id,
            why=why_text,
            fix=fix_text,
            fingerprint=compute_fingerprint(rule_id, path, symbol),
            location=location,
            blocking=blocking,
            source=source,  # type: ignore[arg-type]
        )
        return fid

    def get(self, finding_id: str) -> Finding | None:
        """Get a finding by ID, or None if not found."""
        return self._findings.get(finding_id)

    def delete(self, finding_id: str) -> bool:
        """Delete a finding by ID. Returns True if found and deleted."""
        if finding_id in self._findings:
            del self._findings[finding_id]
            return True
        return False

    def clear(self) -> None:
        """Remove all findings and reset the ID counter."""
        self._findings.clear()
        self._id_gen.reset()
