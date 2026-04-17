"""Reusable finding store for modules that produce Finding objects.

Encapsulates the dict storage, ID generation, CRUD, and clear pattern
that was previously copy-pasted across gap_detector, deep_checks, and
ci_auditor. Each module instantiates its own FindingStore with a
unique ID prefix.

See also: code-review-2026-04-17.md finding F-02
"""

from __future__ import annotations

from lacuna_mcp_server.models.finding_models import (
    Confidence,
    Evidence,
    Finding,
    FindingCategory,
    GapType,
    RQPSTags,
)
from lacuna_mcp_server.utils.id_generator import SequentialIdGenerator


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
    ) -> str:
        """Create a Finding and store it.

        Args:
            category: FindingCategory value string.
            title: Short title.
            summary: Detailed description.
            gap_type: GapType value string.
            risk: Risk score 1-5.
            confidence: Confidence level string.
            recommended_action: Suggested fix.
            evidence_files: Supporting file paths.

        Returns:
            The generated finding ID.
        """
        fid = self._id_gen.next()
        self._findings[fid] = Finding(
            id=fid,
            category=FindingCategory(category),
            title=title,
            summary=summary,
            gap_type=GapType(gap_type),
            risk=risk,
            confidence=Confidence(confidence),
            recommended_action=recommended_action,
            evidence=Evidence(files=evidence_files or []),
            rqps=RQPSTags(risk=risk),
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
