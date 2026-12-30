"""Finding data models for Phase 5 gap detection.

Defines the enums and Pydantic models that represent testing gaps:
GapType (what kind of gap), FindingCategory (which area), Confidence,
Evidence (proof), RQPSTags (R-QPS framework tags), and Finding (the
complete gap record).

Architecture role: Findings are the core output of the audit. They flow
from gap_detector (Phase 5) and deep_checks (Phase 6) into scoring_engine
(Phase 8), then into remediation_planner and comprehensive_exporter.
The Finding model is the most cross-referenced type in the system.

Key design decisions:
- GapType has exactly 6 values matching the master spec's gap taxonomy.
  Adding new types requires updating gap_detector's detection logic.
- Evidence is a separate model (not inline dict) to enforce structure and
  ensure every finding cites proof. The "evidence before opinion" principle
  from the master spec requires at least one Evidence field populated.
- RQPSTags implements the R-QPS composite methodology (Risk, Quadrant,
  Pyramid, Size) - there is no STRIDE equivalent for testing gaps, so
  this custom framework was designed for this project.
- Scoring dimensions (risk, usage, complexity, testability, roi) are on
  Finding rather than a separate model because they're always 1:1 with
  findings and the scoring_engine updates them in place.
- priority_score defaults to 0.0 and is computed by scoring_engine, not
  at creation time, because scoring requires all findings to exist first.

See also: docs/architecture/master-spec.md section 5.3
See also: docs/architecture/master-spec.md section 7 for R-QPS methodology
"""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# ──────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────


class GapType(str, Enum):
    """Classification of what kind of testing gap was found.

    - missing: no test exists for the code
    - weak: test exists but assertions are shallow
    - redundant: duplicate coverage, wasted effort
    - brittle: flaky, order-dependent, timing-sensitive
    - slow: unreasonably slow for its level
    - misconfigured: CI/config issue undermining test value
    """

    MISSING = "missing"
    WEAK = "weak"
    REDUNDANT = "redundant"
    BRITTLE = "brittle"
    SLOW = "slow"
    MISCONFIGURED = "misconfigured"


class FindingCategory(str, Enum):
    """Area of the codebase or test infrastructure the finding relates to."""

    UNIT = "unit"
    INTEGRATION = "integration"
    E2E = "e2e"
    REGRESSION = "regression"
    PERFORMANCE = "performance"
    FUZZING = "fuzzing"
    FLAKINESS = "flakiness"
    DATA_ENV = "data_env"
    CI = "ci"


class Confidence(str, Enum):
    """How confident the server is in this finding.

    - low: heuristic guess, needs human review
    - medium: reasonable evidence, likely correct
    - high: strong evidence from multiple sources
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


# ──────────────────────────────────────────────
# Supporting models
# ──────────────────────────────────────────────


class Evidence(BaseModel):
    """Proof supporting a finding. Every finding must cite evidence.

    At least one field should be populated - findings without evidence
    are opinions, not findings.
    """

    files: list[str] = Field(default_factory=list, description="Source/test file paths")
    tests: list[str] = Field(default_factory=list, description="Related test names")
    commands: list[str] = Field(default_factory=list, description="Commands that reveal the gap")
    artifacts: list[str] = Field(default_factory=list, description="Coverage/CI artifacts")
    line_numbers: list[int] = Field(default_factory=list, description="Relevant line numbers")
    coverage_data: dict[str, Any] | None = Field(default=None, description="Coverage stats if applicable")


class RQPSTags(BaseModel):
    """R-QPS framework tags for composite gap classification.

    Every finding is tagged across four dimensions:
    - Risk (1-5): business impact
    - Quadrant (Q1-Q4): agile testing quadrant
    - Pyramid level: unit/integration/e2e
    - Size: small/medium/large (Google test size)
    """

    risk: int = Field(default=1, description="Risk score 1-5: business impact")
    quadrant: str = Field(default="", description="Agile testing quadrant: Q1-Q4")
    pyramid_level: str = Field(default="", description="Test pyramid level: unit/integration/e2e")
    size: str = Field(default="", description="Google test size: small/medium/large")


# ──────────────────────────────────────────────
# Finding model
# ──────────────────────────────────────────────


class Finding(BaseModel):
    """A single testing gap identified during the audit.

    Findings have stable IDs (TG-001, TG-002, ...) for cross-run diffing.
    Each finding includes evidence, R-QPS tags, scoring dimensions, and
    a recommended action.
    """

    id: str = Field(description="Stable ID like TG-001")
    category: FindingCategory = Field(description="Area: unit, integration, e2e, ci, etc.")
    title: str = Field(description="Short title for the finding")
    summary: str = Field(description="Detailed description of the gap")
    evidence: Evidence = Field(default_factory=Evidence, description="Proof supporting this finding")
    affected_paths: list[str] = Field(default_factory=list, description="Source paths affected")
    gap_type: GapType = Field(description="Gap classification: missing, weak, redundant, etc.")
    rqps: RQPSTags = Field(default_factory=RQPSTags, description="R-QPS framework tags")
    risk: int = Field(default=1, description="Risk score 1-5")
    usage: int = Field(default=1, description="Usage/frequency score 1-5")
    complexity: int = Field(default=1, description="Code complexity score 1-5")
    testability: int = Field(default=1, description="Ease of testing score 1-5")
    roi: int = Field(default=1, description="Return on investment score 1-5")
    priority_score: float = Field(default=0.0, description="Computed priority score")
    confidence: Confidence = Field(default=Confidence.MEDIUM, description="Confidence level")
    recommended_action: str = Field(default="", description="Suggested remediation")
    modifiers_applied: list[str] = Field(
        default_factory=list,
        description="Priority modifier codes applied to this finding (e.g., 'CHANGED_NO_COV')",
    )
    rule_id: str = Field(default="unknown", description="Stable ID of the rule that fired")
    why: str = Field(
        default="No rationale provided.",
        description="One-line reason this finding matters; never empty in exports",
    )
    fix: str = Field(
        default="No fix provided.",
        description="Concrete fix (command or code pattern); never empty in exports",
    )
    fingerprint: str = Field(
        default="",
        description="First 12 hex of SHA-256 over rule_id, repo-relative path and symbol",
    )
    location: str = Field(default="", description="Repo-relative path:line where the rule fired")
    blocking: bool = Field(
        default=False,
        description="True only for deterministic high-confidence rules; model findings never block",
    )
    source: Literal["tool", "model"] = Field(
        default="tool",
        description="Whether a local tool or a model produced this finding",
    )

    @field_validator("why", "fix")
    @classmethod
    def _hint_must_not_be_empty(cls, value: str) -> str:
        """Reject an explicitly empty hint so no export can carry one.

        Defaults are non-empty for backward compatibility with older
        callers. Detectors always pass real hints; the scan exporter runs
        validate_findings() as a second line of defence against mutation.
        """
        if not value or not value.strip():
            raise ValueError("why and fix must not be empty")
        return value
