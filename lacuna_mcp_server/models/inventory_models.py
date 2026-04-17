"""Inventory data models for Phase 2 of the audit workflow.

Defines test classification enums (TestLevel, TestSize) and the Pydantic
models for test entries, source entries, and the aggregate inventory summary.
Populated by tools in tools/test_inventory.py.

Architecture role: The inventory is the foundation for all analysis phases.
Gap detection (Phase 5) compares inventory entries against coverage data to
find untested code. Deep checks (Phase 6) use inventory classifications to
target expensive analysis. The InventorySummary feeds into the step
orchestrator's phase completion auto-detection.

Key design decisions:
- TestLevel and TestSize are separate dimensions (not combined) because a
  unit test can be large (e.g. testing a GPU kernel) and an e2e test can be
  small (e.g. a smoke test hitting a health endpoint).
- IDs use sequential prefixes (T-001, S-001) rather than UUIDs for human
  readability in reports and stable cross-run diffing.
- SourceEntry.is_generated exists because generated code (protobuf stubs,
  ORM models) should be deprioritized in gap detection.

See also: docs/architecture/master-spec.md section 5.2
"""

from enum import Enum

from pydantic import BaseModel, Field

from lacuna_mcp_server.models.project_models import Language

# ──────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────


class TestLevel(str, Enum):
    """Test classification by purpose/scope.

    Maps to the test pyramid and agile testing quadrants.
    Used to identify gaps in test coverage breadth.
    """

    UNIT = "unit"
    INTEGRATION = "integration"
    E2E = "e2e"
    PERFORMANCE = "performance"
    FUZZ = "fuzz"
    PROPERTY = "property"
    SMOKE = "smoke"
    REGRESSION = "regression"
    OTHER = "other"


class TestSize(str, Enum):
    """Google-style test size classification by resource constraints.

    Controls expectations for runtime, isolation, and dependencies.
    - small: no I/O, no network, < 1s
    - medium: localhost/containers OK, < 30s
    - large: external services, browsers, minutes
    """

    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


# ──────────────────────────────────────────────
# Entry models
# ──────────────────────────────────────────────


class TestEntry(BaseModel):
    """A single test file or test function discovered during inventory.

    Entries are created by run_inventory_scan or manually via add_test_entry.
    IDs are stable (T-001, T-002, ...) for cross-referencing in later phases.
    """

    id: str = Field(description="Stable ID like T-001")
    file_path: str = Field(description="Path relative to repo root")
    test_name: str = Field(description="Test function or file name")
    level: TestLevel = Field(description="Test level: unit, integration, e2e, etc.")
    size: TestSize = Field(description="Test size: small, medium, large")
    framework: str = Field(default="", description="Test framework (e.g. pytest, jest)")
    tags: list[str] = Field(default_factory=list, description="User-defined tags")
    estimated_runtime_ms: int | None = Field(default=None, description="Estimated runtime in milliseconds")


class SourceEntry(BaseModel):
    """A source file discovered during inventory.

    Entries are created by run_inventory_scan or manually via add_source_entry.
    IDs are stable (S-001, S-002, ...) for cross-referencing in later phases.
    """

    id: str = Field(description="Stable ID like S-001")
    file_path: str = Field(description="Path relative to repo root")
    language: Language = Field(description="Programming language")
    line_count: int = Field(default=0, description="Number of lines in the file")
    complexity_score: float | None = Field(default=None, description="Cyclomatic complexity or similar")
    is_generated: bool = Field(default=False, description="Whether the file is auto-generated")


class InventorySummary(BaseModel):
    """Aggregate stats from the inventory scan.

    Provides a high-level view of the codebase structure for the LLM
    and for phase completion detection.
    """

    source_roots: list[str] = Field(default_factory=list, description="Detected source directories")
    test_roots: list[str] = Field(default_factory=list, description="Detected test directories")
    test_data_dirs: list[str] = Field(default_factory=list, description="Test data/fixture directories")
    coverage_artifacts: list[str] = Field(default_factory=list, description="Coverage report files found")
    ci_files: list[str] = Field(default_factory=list, description="CI configuration files found")
    benchmark_files: list[str] = Field(default_factory=list, description="Benchmark/perf test files")
    fuzz_targets: list[str] = Field(default_factory=list, description="Fuzz target files")
    total_source_files: int = Field(default=0, description="Total source files discovered")
    total_test_files: int = Field(default=0, description="Total test files discovered")
    tests_by_level: dict[str, int] = Field(default_factory=dict, description="Test count per level")
    tests_by_size: dict[str, int] = Field(default_factory=dict, description="Test count per size")
