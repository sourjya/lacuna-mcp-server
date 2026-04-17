# Lacuna MCP Server — Master Spec

> **Status**: Draft v0.1 — 2026-04-17
> **Inspiration**: [threat-modeling-mcp-server](https://github.com/aws/threat-modeling-mcp-server)
> **Research basis**: `docs/ideas/Designing an Agent-Friendly Prompt and Workflow for Test Gap Discovery.md`

---

## Table of Contents

1. [Vision & Problem Statement](#1-vision--problem-statement)
2. [Design Principles](#2-design-principles)
3. [Architecture Overview](#3-architecture-overview)
4. [Phased Workflow (Mirroring Threat Modeling Pattern)](#4-phased-workflow)
5. [Data Models](#5-data-models)
6. [MCP Tools Inventory](#6-mcp-tools-inventory)
7. [Gap Framework: R-QPS Methodology](#7-gap-framework-r-qps-methodology)
8. [Scoring & Prioritisation](#8-scoring--prioritisation)
9. [Output Contract](#9-output-contract)
10. [Agent Prompt Design](#10-agent-prompt-design)
11. [External Tool Integration](#11-external-tool-integration)
12. [Roadmap & Feature Spec Breakdown](#12-roadmap--feature-spec-breakdown)
13. [Open Design Questions](#13-open-design-questions)

---

## 1. Vision & Problem Statement

### What this is
A **read-only, evidence-first MCP server** that audits a codebase for testing gaps — missing, weak, redundant, brittle, slow, or misconfigured tests — using the same phased, agent-guided workflow that `threat-modeling-mcp-server` uses for security threats.

### What this is NOT
- Not a test runner or test framework.
- Not a coverage dashboard (though it consumes coverage data).
- Not a code-modification tool by default (suggest/apply modes are opt-in).

### The problem
Coverage percentages create false confidence. Teams ship code with 80%+ line coverage that still has:
- No negative-path tests on critical business logic
- Flaky tests masking real regressions
- Zero mutation survival checks on payment/auth code
- Integration seams tested only by mocks
- CI pipelines that silently swallow failures
- No performance regression guardrails

There is no STRIDE-equivalent for testing. This tool fills that gap with a composite methodology (**R-QPS**: Risk, Quadrant, Pyramid, Size) and a structured, phased audit workflow.

### Core value proposition
Like the threat-modeling server steers an LLM through STRIDE phases to produce an actionable threat model, this server steers an LLM through testing-gap phases to produce an actionable test quality report — with machine-readable JSON for CI and human-readable markdown for engineers.

---

## 2. Design Principles

These are lifted directly from what works in the threat-modeling server, adapted for testing:

| # | Principle | How it applies |
|---|-----------|---------------|
| 1 | **Phased workflow with state tracking** | The agent walks through sequential phases (inventory → mapping → gap detection → deep checks → scoring → output). Each phase has completion criteria. Mirrors the 9-phase threat model. |
| 2 | **LLM steered by server, not freestyling** | The MCP server provides structured prompts, tool boundaries, and output schemas. The LLM executes within those rails. |
| 3 | **Evidence before opinion** | Every finding must cite files, line numbers, coverage data, or tool output. No "you should probably add tests for X" without proof. |
| 4 | **Dual-channel output** | Machine-readable JSON (for CI, dashboards, diffing) + human-readable markdown (for PRs, reviews). |
| 5 | **No external API calls** | Like the threat-modeling server, this runs locally using the client's existing LLM. No data leaves the machine beyond what the client already sends. |
| 6 | **Read-only by default** | Default mode is `review`. `suggest` drafts fixes without writing. `apply` writes only within authorised scope. |
| 7 | **Composite methodology over single metric** | R-QPS (Risk, Quadrant, Pyramid, Size) tags every finding across four dimensions instead of relying on coverage alone. |
| 8 | **Incremental and diffable** | Outputs are designed to be diffed between runs. Findings have stable IDs. State persists in `.lacuna/` directory (mirrors `.threatmodel/`). |

---

## 3. Architecture Overview

### Mirroring the threat-modeling-mcp-server structure

```
lacuna_mcp_server/
├── __init__.py
├── server.py                          # FastMCP server, tool registration, instructions
├── models/
│   ├── project_models.py              # ProjectContext, StackDetection (≈ BusinessContext)
│   ├── inventory_models.py            # TestInventory, SourceMap, CoverageArtifact
│   ├── finding_models.py              # Finding, GapType, Evidence, RQPSTags
│   ├── scoring_models.py              # PriorityScore, ScoreWeights
│   └── output_models.py               # AuditReport, RemediationPlan, PRChecklist
├── tools/
│   ├── audit_plan.py                  # ≈ threat_model_plan.py — master plan generation
│   ├── project_context.py             # ≈ business_context.py — stack detection, scope lock
│   ├── test_inventory.py              # ≈ architecture_analyzer.py — enumerate tests, sources, CI
│   ├── coverage_analyzer.py           # ≈ asset_flow_analyzer.py — static + dynamic coverage mapping
│   ├── gap_detector.py                # ≈ threat_generator.py — classify gaps using R-QPS
│   ├── deep_checks.py                 # ≈ trust_boundary_analyzer.py — mutation, flakiness, perf, fuzz
│   ├── ci_auditor.py                  # ≈ code_security_validator.py — CI pipeline analysis
│   ├── scoring_engine.py              # ≈ threat_actor_analyzer.py — risk/usage/complexity/ROI scoring
│   ├── remediation_planner.py         # ≈ assumption_manager.py + mitigation tools — fix suggestions
│   ├── step_orchestrator.py           # ≈ step_orchestrator.py — phase guidance + completion tracking
│   └── data_model_types.py            # ≈ data_model_types.py — enum/type lookups
├── utils/
│   ├── file_utils.py                  # File discovery, language detection
│   ├── state_collector.py             # Aggregate state for progress detection
│   └── comprehensive_exporter.py      # JSON + Markdown export
└── validation/
    ├── enum_validator.py              # Validate enum inputs
    └── instruction_validator.py       # Validate server instructions match tools
```

### Key architectural decisions from the inspiration

1. **Global mutable state per module** — Each tool module owns its own global dict/list (e.g., `findings = {}`, `inventory = {}`). Simple, works for single-session MCP.
2. **`register_tools(mcp)` pattern** — Each module exports a `register_tools` function that decorates handlers with `@mcp.tool()`.
3. **Phase completion auto-detection** — `step_orchestrator.py` inspects global state to determine which phases are done, rather than requiring explicit "mark complete" calls.
4. **Validation at registration** — `instruction_validator.py` checks that every registered tool appears in the server instructions string.
5. **Pydantic models for all data** — Enums for constrained fields, BaseModel for structured data.

---

## 4. Phased Workflow

The threat-modeling server uses 9 phases (1–9, with 7.5). We adapt this to 8 phases for testing gaps:

| Phase | Name | Threat-Model Equivalent | What happens |
|-------|------|------------------------|-------------|
| 1 | **Project Context & Scope Lock** | Phase 1: Business Context | Detect language, framework, test runner, CI system, package manager. Lock scope (paths in/out). Set project metadata. |
| 2 | **Test & Source Inventory** | Phase 2: Architecture Analysis | Enumerate source roots, test roots, fixtures, test data dirs, coverage artifacts, CI files, benchmarks, fuzz targets. Classify tests by level and size. |
| 3 | **Static Test-to-Code Mapping** | Phase 4: Trust Boundary + Phase 5: Asset Flow | Build a map of which tests cover which source files/functions. Use naming conventions, imports, and AST analysis. Identify unmapped source code. |
| 4 | **Dynamic Coverage Analysis** | Phase 5: Asset Flow (continued) | Ingest coverage reports (Cobertura, LCOV, JaCoCo, etc.). Per-test coverage where available. Identify executed-but-weakly-asserted paths. |
| 5 | **Gap Detection & Classification** | Phase 6: Threat Identification | Apply R-QPS framework. Classify gaps: missing, weak, redundant, brittle, slow, misconfigured. Tag each finding with Risk, Quadrant, Pyramid level, Size. |
| 6 | **Targeted Deep Checks** | Phase 3: Threat Actor + Phase 4: Trust Boundary | Run expensive checks only where ROI justifies: mutation testing analysis, flakiness investigation, performance regression checks, fuzz/property test gaps, environment/data isolation audit. |
| 7 | **CI Orchestration Audit** | Phase 7: Mitigation + Phase 7.5: Code Validation | Audit CI config: matrix breadth, fail-fast, artifact retention, report merging, shard balance, concurrency, config linting. |
| 8 | **Scoring, Remediation & Output** | Phase 8: Residual Risk + Phase 9: Output | Score all findings. Generate prioritised remediation plan. Export JSON + Markdown. Produce PR checklist and test templates. |

### Phase completion criteria (auto-detected)

```python
PHASES = {
    1: "Project Context & Scope Lock",
    2: "Test & Source Inventory",
    3: "Static Test-to-Code Mapping",
    4: "Dynamic Coverage Analysis",
    5: "Gap Detection & Classification",
    6: "Targeted Deep Checks",
    7: "CI Orchestration Audit",
    8: "Scoring, Remediation & Output",
}
```

Each phase is marked complete when its primary data structures are populated (same pattern as threat-modeling server's `detect_phase_completion()`).

---

## 5. Data Models

### 5.1 Project Context (≈ BusinessContext)

```python
class Language(str, Enum):
    PYTHON = "Python"
    JAVASCRIPT = "JavaScript"
    TYPESCRIPT = "TypeScript"
    JAVA = "Java"
    CSHARP = "C#"
    GO = "Go"
    RUST = "Rust"
    RUBY = "Ruby"
    PHP = "PHP"
    CPP = "C++"
    OTHER = "Other"

class TestRunner(str, Enum):
    PYTEST = "pytest"
    JEST = "Jest"
    VITEST = "Vitest"
    JUNIT = "JUnit"
    NUNIT = "NUnit"
    XUNIT = "xUnit"
    GO_TEST = "go test"
    CARGO_TEST = "cargo test"
    RSPEC = "RSpec"
    PHPUNIT = "PHPUnit"
    OTHER = "Other"

class CISystem(str, Enum):
    GITHUB_ACTIONS = "GitHub Actions"
    GITLAB_CI = "GitLab CI"
    CIRCLECI = "CircleCI"
    JENKINS = "Jenkins"
    AZURE_DEVOPS = "Azure DevOps"
    AWS_CODEBUILD = "AWS CodeBuild"
    BITBUCKET = "Bitbucket Pipelines"
    OTHER = "Other"
    NONE = "None"

class AuditMode(str, Enum):
    REVIEW = "review"       # Read-only analysis
    SUGGEST = "suggest"     # Analysis + draft fixes (no writes)
    APPLY = "apply"         # Analysis + write fixes within scope

class ProjectContext(BaseModel):
    description: str = ""
    repo_root: str = ""
    default_branch: str = "main"
    languages: List[Language] = []
    test_runners: List[TestRunner] = []
    ci_system: Optional[CISystem] = None
    package_managers: List[str] = []
    frameworks: List[str] = []
    paths_included: List[str] = []
    paths_excluded: List[str] = []
    audit_mode: AuditMode = AuditMode.REVIEW
    max_files: Optional[int] = None
    max_runtime_minutes: Optional[int] = None
```

### 5.2 Inventory Models (≈ Architecture Models)

```python
class TestLevel(str, Enum):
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
    SMALL = "small"       # No I/O, no network, no DB — fast, hermetic
    MEDIUM = "medium"     # May use localhost, containers, tmp files
    LARGE = "large"       # External services, browsers, full stack

class TestEntry(BaseModel):
    id: str
    file_path: str
    test_name: str
    level: TestLevel
    size: TestSize
    framework: str
    tags: List[str] = []
    estimated_runtime_ms: Optional[int] = None

class SourceEntry(BaseModel):
    id: str
    file_path: str
    language: Language
    line_count: int
    complexity_score: Optional[float] = None  # Cyclomatic or similar
    is_generated: bool = False

class InventorySummary(BaseModel):
    source_roots: List[str] = []
    test_roots: List[str] = []
    test_data_dirs: List[str] = []
    coverage_artifacts: List[str] = []
    ci_files: List[str] = []
    benchmark_files: List[str] = []
    fuzz_targets: List[str] = []
    total_source_files: int = 0
    total_test_files: int = 0
    tests_by_level: Dict[str, int] = {}
    tests_by_size: Dict[str, int] = {}
```

### 5.3 Finding Models (≈ Threat Models)

```python
class GapType(str, Enum):
    MISSING = "missing"             # No test exists
    WEAK = "weak"                   # Test exists but assertions are shallow
    REDUNDANT = "redundant"         # Duplicate coverage, wasted effort
    BRITTLE = "brittle"             # Flaky, order-dependent, timing-sensitive
    SLOW = "slow"                   # Unreasonably slow for its level
    MISCONFIGURED = "misconfigured" # CI/config issue undermining test value

class FindingCategory(str, Enum):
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
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

class Evidence(BaseModel):
    files: List[str] = []
    tests: List[str] = []
    commands: List[str] = []
    artifacts: List[str] = []
    line_numbers: List[int] = []
    coverage_data: Optional[Dict[str, Any]] = None

class RQPSTags(BaseModel):
    """R-QPS framework tags for each finding."""
    risk: int = 1           # 1-5: business impact, security, data integrity
    quadrant: str = ""      # Agile Testing Quadrant: Q1-Q4
    pyramid_level: str = "" # unit / integration / e2e
    size: str = ""          # small / medium / large

class Finding(BaseModel):
    id: str                              # Stable ID like "TG-001"
    category: FindingCategory
    title: str
    summary: str
    evidence: Evidence
    affected_paths: List[str] = []
    uncovered_code_refs: List[str] = []
    gap_type: GapType
    rqps: RQPSTags
    risk: int = 1                        # 1-5
    usage: int = 1                       # 1-5
    complexity: int = 1                  # 1-5
    testability: int = 1                 # 1-5
    roi: int = 1                         # 1-5
    priority_score: float = 0.0
    confidence: Confidence = Confidence.MEDIUM
    recommended_action: str = ""
    authorization_required: bool = False
```

---

## 6. MCP Tools Inventory

Organised by module, following the `register_tools(mcp)` pattern.

### 6.1 `audit_plan.py` — Master Plan

| Tool | Description |
|------|-------------|
| `get_test_gap_audit_plan` | Returns the full phased audit plan in markdown. Detects code in directory. |

### 6.2 `project_context.py` — Phase 1

| Tool | Description |
|------|-------------|
| `set_project_context` | Set project description, languages, frameworks, test runners, CI, scope — all in one call |
| `get_project_context` | Return current project context |
| `detect_project_stack` | Auto-detect language, framework, test runner, CI from repo files |
| `validate_project_context_completeness` | Check all required fields are set before proceeding |
| `clear_project_context` | Reset project context |

### 6.3 `test_inventory.py` — Phase 2

| Tool | Description |
|------|-------------|
| `run_inventory_scan` | Enumerate source roots, test roots, fixtures, CI files, coverage artifacts |
| `add_test_entry` | Manually add/correct a test entry |
| `add_source_entry` | Manually add/correct a source entry |
| `list_test_entries` | List tests, optionally filtered by level/size |
| `list_source_entries` | List source files, optionally filtered by language |
| `get_inventory_summary` | Return aggregate inventory stats |
| `clear_inventory` | Reset inventory |

### 6.4 `coverage_analyzer.py` — Phase 3 & 4

| Tool | Description |
|------|-------------|
| `ingest_coverage_report` | Parse Cobertura XML, LCOV, JaCoCo XML, or JSON coverage |
| `build_static_test_map` | Map tests to source files via naming conventions + imports |
| `get_coverage_summary` | Return coverage stats per file/module |
| `list_uncovered_files` | List source files with zero or below-threshold coverage |
| `list_weakly_covered_files` | List files with high line coverage but low branch/mutation coverage |
| `clear_coverage_data` | Reset coverage data |

### 6.5 `gap_detector.py` — Phase 5

| Tool | Description |
|------|-------------|
| `detect_gaps` | Run gap detection using R-QPS framework against inventory + coverage |
| `add_finding` | Manually add a finding |
| `update_finding` | Update an existing finding |
| `list_findings` | List findings, optionally filtered by category/gap_type/confidence |
| `get_finding` | Get details of a specific finding |
| `delete_finding` | Remove a finding |
| `clear_findings` | Reset all findings |

### 6.6 `deep_checks.py` — Phase 6

| Tool | Description |
|------|-------------|
| `analyze_mutation_gaps` | Identify code that would benefit from mutation testing |
| `analyze_flakiness` | Detect flaky test indicators (retries, sleeps, shared state, ordering) |
| `analyze_performance_gaps` | Identify performance-sensitive code without benchmarks |
| `analyze_fuzz_property_gaps` | Identify parser/input code without fuzz or property tests |
| `analyze_data_env_isolation` | Check test data setup, teardown, fixture isolation |

### 6.7 `ci_auditor.py` — Phase 7

| Tool | Description |
|------|-------------|
| `audit_ci_config` | Analyze CI configuration for testing issues |
| `list_ci_findings` | List CI-specific findings |
| `get_ci_summary` | Return CI audit summary |

### 6.8 `scoring_engine.py` — Phase 8

| Tool | Description |
|------|-------------|
| `score_all_findings` | Apply priority scoring formula to all findings |
| `get_scoring_weights` | Return current scoring weights |
| `set_scoring_weights` | Override default scoring weights |

### 6.9 `remediation_planner.py` — Phase 8

| Tool | Description |
|------|-------------|
| `generate_remediation_plan` | Create prioritised remediation tiers (now/next/later) |
| `generate_test_templates` | Produce suggested test skeletons for top findings |
| `generate_pr_checklist` | Produce a PR checklist based on findings |
| `add_assumption` | Document an assumption about the test landscape |
| `list_assumptions` | List all assumptions |

### 6.10 `step_orchestrator.py` — Cross-cutting

| Tool | Description |
|------|-------------|
| `get_phase_N_guidance` | Detailed guidance for phase N (one tool per phase, 1–8) |
| `get_current_phase_status` | Current phase + completion percentages |
| `advance_phase` | Mark current phase complete, move to next |
| `follow_audit_plan` | Get guidance for current or specified phase |
| `get_audit_progress` | Overall progress report |
| `execute_full_audit` | Run all phases end-to-end (for CI integration) |

### 6.11 Export & Output

| Tool | Description |
|------|-------------|
| `export_audit_report` | Export comprehensive JSON + Markdown to `.lacuna/` |
| `export_findings_json` | Export findings-only JSON (for CI diffing) |

---

## 7. Gap Framework: R-QPS Methodology

Since there is no STRIDE-equivalent for testing gaps, we use a composite framework. Every finding is tagged across four dimensions:

### R — Risk-Based Testing (ISTQB)
Test effort proportional to quality risk, not line count.

| Score | Meaning |
|-------|---------|
| 1 | Low risk — cosmetic, non-critical path |
| 2 | Minor — internal tooling, admin features |
| 3 | Moderate — standard user-facing features |
| 4 | High — auth, payments, data integrity, external APIs |
| 5 | Critical — security, compliance, money movement, PII |

### Q — Agile Testing Quadrants
Ensures breadth of test types:

| Quadrant | Focus | Examples |
|----------|-------|---------|
| Q1 | Technology-facing, supports dev | Unit tests, component tests |
| Q2 | Business-facing, supports dev | Functional tests, story tests, API tests |
| Q3 | Business-facing, critiques product | Exploratory, usability, UAT |
| Q4 | Technology-facing, critiques product | Performance, security, load tests |

### P — Test Pyramid
Economic portfolio balance:

| Level | Expectation |
|-------|-------------|
| Unit | Many, fast, isolated — the base |
| Integration | Moderate count, test seams between components |
| E2E | Few, expensive, cover critical user journeys only |

### S — Test Size (Google model)
Isolation and dependency scope:

| Size | Constraints |
|------|------------|
| Small | No I/O, no network, no sleep, single process, < 1s |
| Medium | Localhost OK, containers OK, tmp files OK, < 30s |
| Large | External services, browsers, full stack, minutes |

---

## 8. Scoring & Prioritisation

### Base formula

```
priority_score =
  0.30 × risk +
  0.20 × usage +
  0.15 × complexity +
  0.15 × testability +
  0.20 × roi
```

### Modifiers

| Condition | Modifier |
|-----------|----------|
| Area changed in current diff, lacks direct coverage | +0.5 |
| Finding affects a flaky or quarantined test | +0.5 |
| No CI artifact to debug failures | +0.5 |
| Low-risk generated code | −0.5 |
| Remediation requires architecture work outside scope | −0.5 |

### Dimension definitions

- **Risk** (1–5): Business impact, security sensitivity, data integrity, money movement, compliance surface.
- **Usage** (1–5): Execution frequency, request volume, hot paths, historically changed files.
- **Complexity** (1–5): Branch density, async flows, concurrency, heavy state, multi-service boundaries.
- **Testability** (1–5): How easy to create deterministic seams, local fixtures, fakes, containerised deps.
- **ROI** (1–5): Expected confidence gain per engineering hour.

### Priority tiers

| Tier | Score range | Action |
|------|------------|--------|
| **Now** | ≥ 4.0 | Fix in current sprint |
| **Next** | 2.5 – 3.9 | Schedule for next sprint |
| **Later** | < 2.5 | Backlog, revisit quarterly |

---

## 9. Output Contract

### 9.1 JSON Schema (abbreviated)

Stored in `.lacuna/audit_report_<timestamp>.json`:

```json
{
  "run_metadata": {
    "repo": "string",
    "commit_or_ref": "string",
    "mode": "review | suggest | apply",
    "timestamp": "ISO8601",
    "scope": { "paths_included": [], "paths_excluded": [] },
    "detected_stack": { "languages": [], "test_runners": [], "ci_systems": [] }
  },
  "inventory": {
    "source_roots": [], "test_roots": [], "coverage_artifacts": [],
    "ci_files": [], "total_source_files": 0, "total_test_files": 0,
    "tests_by_level": {}, "tests_by_size": {}
  },
  "findings": [
    {
      "id": "TG-001",
      "category": "unit|integration|e2e|...",
      "gap_type": "missing|weak|redundant|brittle|slow|misconfigured",
      "title": "string",
      "summary": "string",
      "evidence": { "files": [], "tests": [], "line_numbers": [] },
      "rqps": { "risk": 4, "quadrant": "Q1", "pyramid_level": "unit", "size": "small" },
      "priority_score": 4.2,
      "confidence": "high",
      "recommended_action": "string"
    }
  ],
  "remediation_plan": [
    { "priority_tier": "now|next|later", "goal": "string", "tasks": [], "estimated_effort": "S|M|L" }
  ],
  "suggested_test_templates": [
    { "name": "string", "level": "unit|integration|...", "template": "string" }
  ],
  "pr_checklist": [ "string" ]
}
```

### 9.2 Markdown Report

Stored in `.lacuna/audit_report_<timestamp>.md`. Contains:

1. Executive summary
2. Inventory stats
3. Findings grouped by category, sorted by priority
4. Remediation roadmap (now / next / later)
5. Suggested test templates
6. PR checklist

### 9.3 Diffing between runs

Findings use stable IDs (`TG-001`, `TG-002`, ...). Consecutive runs can be diffed to show:
- New gaps introduced
- Gaps resolved
- Score changes

---

## 10. Agent Prompt Design

The server steers the LLM using structured prompt blocks (same approach as threat-modeling server). The agent prompt is assembled from tagged sections:

### Prompt structure

```
<role>
You are a senior software test architecture auditor.
</role>

<objective>
Audit this repository for testing gaps across unit, integration, e2e, regression,
performance, fuzzing, flaky tests, test data/environment, and CI orchestration.
</objective>

<inputs>
Repository: {{repo_root}}
Mode: {{audit_mode}}
Stack: {{detected_stack}}
Scope: {{paths_included}} / {{paths_excluded}}
Coverage artifacts: {{coverage_paths}}
</inputs>

<rules>
- {{mode}}-specific rules (review/suggest/apply)
- Work in phase order: inventory → map → detect → deep-check → score → output
- Distinguish evidence from inference
- Treat high coverage as insufficient proof of quality
</rules>

<output_contract>
Return findings JSON matching schema + markdown report.
</output_contract>

<completion_criteria>
Done means: all phases evaluated, every finding has evidence + confidence + priority,
no unauthorised code changes made.
</completion_criteria>
```

### Mode-specific behaviour

| Mode | Can read code | Can draft fixes | Can write files | Requires approval |
|------|:---:|:---:|:---:|:---:|
| `review` | ✅ | ❌ | ❌ | No |
| `suggest` | ✅ | ✅ (in output only) | ❌ | No |
| `apply` | ✅ | ✅ | ✅ (within scope) | Yes — plan shown first |

---

## 11. External Tool Integration

The server itself does NOT shell out to external tools. Instead, it:
1. Detects which tools are available/relevant based on the stack.
2. Provides the LLM with the correct commands to run.
3. Ingests the output artifacts (coverage XML, JUnit XML, mutation reports).

### Coverage tools (by ecosystem)

| Ecosystem | Tool | Command hint | Output format |
|-----------|------|-------------|---------------|
| Python | pytest-cov | `pytest --cov --cov-report=xml --cov-context=test` | Cobertura XML |
| JS/TS | Jest | `npx jest --coverage` | Istanbul JSON/LCOV |
| JS/TS | Vitest | `npx vitest run --coverage` | V8/Istanbul |
| Java | JaCoCo | `mvn test jacoco:report` | JaCoCo XML |
| Rust | llvm-cov | `RUSTFLAGS="-C instrument-coverage" cargo test` | LCOV |
| Go | go test | `go test -coverprofile=coverage.out ./...` | Go cover |

### Mutation tools

| Ecosystem | Tool | Command hint |
|-----------|------|-------------|
| Python | mutmut | `mutmut run` |
| JS/TS | Stryker | `npx stryker run` |
| Java | PIT | `mvn pitest:mutationCoverage` |
| .NET | Stryker.NET | `dotnet stryker` |
| PHP | Infection | `vendor/bin/infection` |

### Flakiness & isolation

| Tool | Purpose |
|------|---------|
| pytest `-n auto` | Expose parallelism issues |
| Playwright `--shard` | Shard E2E, merge reports |
| Testcontainers | Hermetic integration deps |
| pytest `tmp_path` / `monkeypatch` | File/env isolation |

### Performance & fuzzing

| Tool | Purpose |
|------|---------|
| pytest-benchmark | Python perf regression |
| k6 | HTTP load/perf thresholds |
| JMH | JVM microbenchmarks |
| Hypothesis | Python property-based testing |
| libFuzzer | C/C++ coverage-guided fuzzing |

---

## 12. Roadmap & Feature Spec Breakdown

Each item below becomes its own Kiro feature spec, torn down from this master spec.

### Milestone 1: Foundation (MVP)
| Spec | Scope | Depends on |
|------|-------|-----------|
| `spec-01-server-skeleton` | FastMCP server, `register_tools` pattern, pyproject.toml, `.lacuna/` output dir | — |
| `spec-02-project-context` | `project_context.py` + `project_models.py` — set/get/detect/validate context | spec-01 |
| `spec-03-step-orchestrator` | `step_orchestrator.py` — phase definitions, guidance, completion tracking, advance | spec-01 |
| `spec-04-data-model-types` | `data_model_types.py` — enum lookups for all models | spec-02 |

### Milestone 2: Inventory & Mapping
| Spec | Scope | Depends on |
|------|-------|-----------|
| `spec-05-test-inventory` | `test_inventory.py` + `inventory_models.py` — scan, classify, CRUD test/source entries | spec-02 |
| `spec-06-coverage-analyzer` | `coverage_analyzer.py` — ingest coverage reports, static mapping, coverage summary | spec-05 |

### Milestone 3: Gap Detection
| Spec | Scope | Depends on |
|------|-------|-----------|
| `spec-07-finding-models` | `finding_models.py` — Finding, GapType, Evidence, RQPSTags, Confidence | spec-01 |
| `spec-08-gap-detector` | `gap_detector.py` — R-QPS classification, CRUD findings | spec-06, spec-07 |
| `spec-09-scoring-engine` | `scoring_engine.py` + `scoring_models.py` — priority formula, weights, modifiers | spec-07 |

### Milestone 4: Deep Checks
| Spec | Scope | Depends on |
|------|-------|-----------|
| `spec-10-deep-mutation` | `deep_checks.py` (mutation analysis portion) | spec-08 |
| `spec-11-deep-flakiness` | `deep_checks.py` (flakiness analysis portion) | spec-08 |
| `spec-12-deep-perf-fuzz` | `deep_checks.py` (performance + fuzz/property analysis) | spec-08 |
| `spec-13-deep-data-env` | `deep_checks.py` (data/environment isolation analysis) | spec-08 |
| `spec-14-ci-auditor` | `ci_auditor.py` — CI config analysis, matrix, artifacts, sharding | spec-05 |

### Milestone 5: Output & Remediation
| Spec | Scope | Depends on |
|------|-------|-----------|
| `spec-15-remediation-planner` | `remediation_planner.py` — plan, templates, PR checklist, assumptions | spec-09 |
| `spec-16-exporter` | `comprehensive_exporter.py` — JSON + Markdown export, `.lacuna/` persistence | spec-09, spec-15 |
| `spec-17-audit-plan` | `audit_plan.py` — master plan generation, full-audit execution | all above |

### Milestone 6: Polish & Modes
| Spec | Scope | Depends on |
|------|-------|-----------|
| `spec-18-suggest-mode` | Suggest mode — draft test skeletons, fixture designs, CI snippets | spec-15 |
| `spec-19-apply-mode` | Apply mode — write fixes within authorised scope, plan-then-execute | spec-18 |
| `spec-20-diff-between-runs` | Stable finding IDs, run comparison, delta reporting | spec-16 |

---

## 13. Design Decisions (Resolved)

### Q1: Scope of "read-only" in review mode
**Decision: Option C - Hybrid.**
Server reads structured artifacts (coverage XML, JUnit XML, CI YAML, `pyproject.toml`, `package.json`) directly. LLM reads source/test code via the client's file tools. This gives us reliable parsing of machine-readable formats while keeping the LLM responsible for semantic code understanding.

### Q2: Coverage report ingestion
**Decision: Server parses coverage reports itself.**
Cobertura XML, LCOV, and JaCoCo XML are well-defined formats. Asking the LLM to parse XML is wasteful and error-prone. The server will have parsers for these formats and expose the data via tools.

### Q3: State persistence
**Decision: Option A - In-memory, export on demand.**
Same pattern as the threat-modeling server. Simple, proven, no file-locking complexity. Export to `.lacuna/` when the user asks. We can add auto-persist later if needed (it's additive, not architectural).

### Q4: Language scope for MVP
**Decision: Option C - Language-agnostic from day one.**
The data models (TestLevel, TestSize, Finding, etc.) are already language-agnostic. The language-specific parts are only in stack detection and tool command hints - both are just enum values and strings. Starting language-agnostic costs almost nothing extra and avoids a painful refactor later.

### Q5: CI integration from the start?
**Decision: Interactive-only for v1.**
`execute_full_audit` is a nice-to-have but not MVP. The phased interactive workflow is the core value. CI integration can be added as a thin wrapper later.

### Q6: Relationship to threat-modeling server
**Decision: Option A - Completely standalone.**
Separate install, separate MCP server. Same architectural patterns (FastMCP, register_tools, Pydantic models, step orchestrator) but no runtime dependency. Correlation with `.threatmodel/` can be added as an optional feature in Milestone 6.

### Q7: Naming
**Decision: Keep `lacuna-mcp-server`.**
It mirrors the inspiration project's naming convention. The Python package will be `lacuna_mcp_server` (shorter, valid Python identifier).

### Q8: Diff mode priority
**Decision: Low priority for v1, but design for it.**
Finding IDs will be stable from day one (sequential `TG-001`, `TG-002`). Export format will include `run_metadata.commit_or_ref`. Actual diff logic deferred to Milestone 6 (`spec-20-diff-between-runs`).

---

> All design questions resolved. Specs below are written against these decisions.
