# Lacuna MCP Server - Architecture

> How the system works, how data flows, and how the pieces fit together.

## System Overview

Lacuna is an MCP (Model Context Protocol) server that an LLM agent connects to via stdio. The agent calls tools to walk through an 8-phase audit of a codebase's test quality. All processing is local - no data leaves the machine.

```mermaid
graph LR
    User([Developer]) --> Client[AI Client<br/>Kiro / Cline / Claude]
    Client -->|stdio JSON-RPC| Server[Lacuna MCP Server<br/>FastMCP]
    Server -->|reads| Repo[(Target<br/>Repository)]
    Server -->|writes| Output[(.lacuna/<br/>Reports)]
```

## Package Structure

```mermaid
graph TD
    subgraph server.py
        MCP[FastMCP Instance]
        REG[Tool Registration Loop]
        VAL[Instruction Validator]
    end

    subgraph models/
        PM[project_models.py<br/>Language, TestRunner, CISystem,<br/>AuditMode, ProjectContext]
        IM[inventory_models.py<br/>TestLevel, TestSize, TestEntry,<br/>SourceEntry, InventorySummary]
        FM[finding_models.py<br/>GapType, FindingCategory, Confidence,<br/>Evidence, RQPSTags, Finding]
        CM[coverage_models.py<br/>FileCoverage]
    end

    subgraph tools/
        AP[audit_plan.py]
        PC[project_context.py]
        SO[step_orchestrator.py]
        DM[data_model_types.py]
        TI[test_inventory.py]
        CA[coverage_analyzer.py]
        GD[gap_detector.py]
        SE[scoring_engine.py]
        DC[deep_checks.py]
        CI[ci_auditor.py]
        RP[remediation_planner.py]
        SM[suggest_mode.py]
        AM[apply_mode.py]
        DR[diff_between_runs.py]
        AA[ast_analyzer.py]
    end

    subgraph utils/
        FU[file_utils.py]
        SC[state_collector.py]
        CE[comprehensive_exporter.py]
        IG[id_generator.py]
        FS[finding_store.py]
        TS[test_skeleton.py]
    end

    subgraph rules/
        PY_RULES[python_test_anti_patterns.yml]
        JS_RULES[js_test_anti_patterns.yml]
    end

    subgraph validation/
        IV[instruction_validator.py]
    end

    REG --> tools/
    SO --> SC
    SC -.->|lazy import| tools/
    CE --> FU
```

## 8-Phase Audit Workflow

The LLM walks through these phases sequentially. Each phase has dedicated tools, and the step orchestrator auto-detects completion from actual data.

```mermaid
graph TD
    P1[Phase 1<br/>Project Context<br/>& Scope Lock] --> P2[Phase 2<br/>Test & Source<br/>Inventory]
    P2 --> P3[Phase 3<br/>Static Test-to-Code<br/>Mapping]
    P3 --> P4[Phase 4<br/>Dynamic Coverage<br/>Analysis]
    P4 --> P5[Phase 5<br/>Gap Detection<br/>& Classification]
    P5 --> P6[Phase 6<br/>Targeted<br/>Deep Checks]
    P6 --> P7[Phase 7<br/>CI Orchestration<br/>Audit]
    P7 --> P8[Phase 8<br/>Scoring, Remediation<br/>& Output]

    style P1 fill:#4a9eff,color:#fff
    style P2 fill:#4a9eff,color:#fff
    style P3 fill:#6cb4ee,color:#fff
    style P4 fill:#6cb4ee,color:#fff
    style P5 fill:#f5a623,color:#fff
    style P6 fill:#f5a623,color:#fff
    style P7 fill:#f5a623,color:#fff
    style P8 fill:#7ed321,color:#fff
```

| Phase | Module | Tools | What Happens |
|-------|--------|-------|-------------|
| 1 | project_context.py | 5 | Detect languages, test runners, CI. Lock scope. |
| 2 | test_inventory.py | 7 | Scan and classify all source/test files. |
| 3 | coverage_analyzer.py | 6 | Map tests to source, per-test coverage ingestion. |
| 4 | coverage_analyzer.py | 4 | Parse coverage reports (Cobertura XML, LCOV). |
| 5 | gap_detector.py + ast_analyzer.py | 11 | Classify gaps using R-QPS, AST analysis. |
| 6 | deep_checks.py | 9 | Mutation, flakiness, perf, fuzz analysis + guidance. |
| 7 | ci_auditor.py | 4 | Audit CI config, run external linters. |
| 8 | scoring_engine.py + remediation_planner.py + exporter | 11 | Score with modifiers, plan, export. |

## Data Flow

This diagram shows how data moves through the system during a full audit.

```mermaid
flowchart TD
    subgraph "Phase 1: Context"
        REPO[Target Repository] -->|file presence| DETECT[detect_project_stack]
        DETECT -->|user confirms| CTX[(ProjectContext<br/>languages, runners, CI)]
    end

    subgraph "Phase 2: Inventory"
        REPO -->|rglob scan| SCAN[run_inventory_scan]
        SCAN --> TESTS[(TestEntry dict<br/>T-001, T-002, ...)]
        SCAN --> SOURCES[(SourceEntry dict<br/>S-001, S-002, ...)]
        SCAN --> SUMMARY[(InventorySummary<br/>roots, CI files, artifacts)]
    end

    subgraph "Phase 3-4: Coverage"
        COV_FILE[coverage.xml<br/>coverage.lcov] -->|parse| INGEST[ingest_coverage_report]
        INGEST --> FCOV[(FileCoverage dict<br/>per-file line/branch rates)]
        TESTS --> MAP[build_static_test_map]
        SOURCES --> MAP
        MAP --> T2S[(test_to_source_map)]
        MAP --> S2T[(source_to_test_map)]
    end

    subgraph "Phase 5: Gap Detection"
        SOURCES --> GAPS[detect_gaps]
        S2T --> GAPS
        FCOV --> GAPS
        GAPS --> FINDINGS[(Findings dict<br/>TG-001, TG-002, ...)]
    end

    subgraph "Phase 6-7: Deep Checks & CI"
        FCOV --> DEEP[deep_checks analyzers]
        TESTS --> DEEP
        SOURCES --> DEEP
        DEEP --> DC_FINDINGS[(Deep Check Findings<br/>DC-001, DC-002, ...)]
        REPO --> CI_AUDIT[audit_ci_config]
        CI_AUDIT --> CI_FINDINGS[(CI Findings<br/>CI-001, CI-002, ...)]
    end

    subgraph "Phase 8: Output"
        FINDINGS --> SCORE[score_all_findings]
        SCORE --> PLAN[generate_remediation_plan]
        PLAN --> EXPORT[export_audit_report]
        EXPORT --> JSON[(.lacuna/audit_report.json)]
        EXPORT --> MD[(.lacuna/audit_report.md)]
    end
```

## State Management

All state is in-memory, held in module-level dicts. No database, no file persistence during the session. Export to `.lacuna/` on demand.

```mermaid
graph LR
    subgraph "Module-Level Global State"
        A[project_context.py<br/>_project_context]
        B[test_inventory.py<br/>_test_entries<br/>_source_entries<br/>_inventory_summary]
        C[coverage_analyzer.py<br/>_file_coverages<br/>_test_to_source_map<br/>_source_to_test_map<br/>_per_test_data<br/>_file_to_tests]
        D[gap_detector.py<br/>FindingStore TG-]
        E[deep_checks.py<br/>FindingStore DC-]
        F[ci_auditor.py<br/>FindingStore CI-]
        G[scoring_engine.py<br/>_weights]
        H[remediation_planner.py<br/>_assumptions]
        I[step_orchestrator.py<br/>_current_phase<br/>_phase_completion]
        J[suggest_mode.py<br/>_suggested_templates]
        K[diff_between_runs.py<br/>_previous_findings<br/>_run_history]
    end

    SC[state_collector.py] -.->|lazy reads| A
    SC -.->|lazy reads| B
    SC -.->|lazy reads| C
    SC -.->|lazy reads| D
    SC -.->|lazy reads| E
    SC -.->|lazy reads| F
    SC -.->|lazy reads| H

    I -->|calls| SC
```

The state_collector uses lazy imports (deferred `from module import var`) to avoid circular dependencies. It reads state without modifying it.

Four modules (gap_detector, deep_checks, ci_auditor, local_gate_auditor) use the shared `FindingStore` class from `utils/finding_store.py`, which encapsulates the dict, ID generation, and CRUD operations. Each module instantiates its own store with a unique prefix (TG-, DC-, CI-, LG-).

## Tool Registration Pattern

Every tool module follows the same pattern. server.py reads `LACUNA_PROFILE` at import: `core` (default) calls `core_tools.register_tools(mcp)` for the 5 core tools; `full` loops through `TOOL_MODULES` and calls `register_tools(mcp)` on each (79 tools).

```mermaid
sequenceDiagram
    participant S as server.py
    participant M as tool_module.py
    participant F as FastMCP

    S->>M: import module
    S->>M: module.register_tools(mcp)
    M->>F: @mcp.tool() decorators
    F-->>F: Store tool handlers

    Note over S: core: core_tools only. full: repeat for every TOOL_MODULES entry

    S->>F: _validate_server()
    F-->>S: Check all tools in SERVER_INSTRUCTIONS
```

## Phase Completion Auto-Detection

The step orchestrator doesn't require manual "mark complete" calls. It infers progress by checking what data exists.

```mermaid
graph TD
    SO[step_orchestrator<br/>_detect_completion] --> SC[state_collector<br/>get_state_summary]

    SC --> P1{ProjectContext<br/>has description?<br/>has languages?}
    SC --> P2{test_entries > 0?<br/>source_entries > 0?}
    SC --> P3{test_to_source_map > 0?}
    SC --> P4{file_coverages > 0?}
    SC --> P5{findings > 0?}
    SC --> P6{deep_check_findings > 0?}
    SC --> P7{ci_findings > 0?}
    SC --> P8{scored findings > 0?}

    P1 -->|50% each| C1[Phase 1: 0-100%]
    P2 -->|50% each| C2[Phase 2: 0-100%]
    P3 --> C3[Phase 3: 0 or 100%]
    P4 --> C4[Phase 4: 0 or 100%]
    P5 --> C5[Phase 5: 0 or 100%]
    P6 --> C6[Phase 6: 0 or 100%]
    P7 --> C7[Phase 7: 0 or 100%]
    P8 --> C8[Phase 8: 0 or 100%]
```

## Scoring Formula

Findings are scored using a weighted formula that produces a 1.0-5.0 priority score. After the base score is computed, context-aware modifiers (+/-0.5) are applied and the result is clamped. Tier thresholds are centralized as `TIER_NOW_THRESHOLD` (3.5) and `TIER_NEXT_THRESHOLD` (2.5) in `scoring_engine.py` - the single source of truth used by scoring, remediation, and export.

```
base_score   = 0.30 x risk
             + 0.20 x usage
             + 0.15 x complexity
             + 0.15 x testability
             + 0.20 x roi

final_score  = clamp(base_score + sum(modifiers), 1.0, 5.0)
```

### Priority Modifiers

| Modifier | Value | Trigger |
|----------|-------|---------|
| CHANGED_NO_COV | +0.5 | Changed code with no test coverage |
| FLAKY_CRITICAL | +0.5 | Associated with flaky/quarantined test |
| NO_CI_ARTIFACT | +0.5 | No CI artifact for debugging this area |
| AUTO_GENERATED | -0.5 | Auto-generated, low-risk code |
| OUT_OF_SCOPE_ARCH | -0.5 | Requires architecture work outside audit scope |

```mermaid
graph LR
    subgraph "Dimensions (1-5 each)"
        R[Risk<br/>0.30]
        U[Usage<br/>0.20]
        C[Complexity<br/>0.15]
        T[Testability<br/>0.15]
        I[ROI<br/>0.20]
    end

    R --> SCORE((Priority<br/>Score<br/>1.0-5.0))
    U --> SCORE
    C --> SCORE
    T --> SCORE
    I --> SCORE

    SCORE --> NOW[NOW >= 3.5<br/>Fix this sprint]
    SCORE --> NEXT[NEXT >= 2.5<br/>Schedule next sprint]
    SCORE --> LATER[LATER < 2.5<br/>Backlog]

    style NOW fill:#d0021b,color:#fff
    style NEXT fill:#f5a623,color:#fff
    style LATER fill:#7ed321,color:#fff
```

## R-QPS Gap Classification

Every finding is tagged across four dimensions. There is no STRIDE equivalent for testing - R-QPS is a composite methodology designed for this project.

```mermaid
graph TD
    subgraph "R - Risk (ISTQB)"
        R1[1: Cosmetic]
        R2[2: Internal tooling]
        R3[3: User-facing features]
        R4[4: Auth, payments, APIs]
        R5[5: Security, compliance, PII]
    end

    subgraph "Q - Quadrant (Agile)"
        Q1[Q1: Tech-facing, supports dev<br/>Unit, component tests]
        Q2[Q2: Biz-facing, supports dev<br/>Functional, API tests]
        Q3[Q3: Biz-facing, critiques product<br/>Exploratory, UAT]
        Q4[Q4: Tech-facing, critiques product<br/>Performance, security tests]
    end

    subgraph "P - Pyramid"
        PU[Unit - many, fast]
        PI[Integration - moderate]
        PE[E2E - few, expensive]
    end

    subgraph "S - Size (Google)"
        SS[Small: no I/O, < 1s]
        SM[Medium: localhost, < 30s]
        SL[Large: external, minutes]
    end
```

## Output Format

Reports are exported to `.lacuna/` with timestamps for cross-run diffing.

```
.lacuna/
  audit_report_20260417_143000.json    # Full report with metadata
  audit_report_20260417_143000.md      # Human-readable markdown
  findings_20260417_143000.json        # Findings-only for CI diffing
```

The JSON report structure:

```json
{
  "run_metadata": {
    "schema_version": "2.0",
    "timestamp": "2026-04-17T14:30:00Z",
    "total_findings": 12,
    "audit_mode": "review",
    "detected_stack": {
      "languages": ["Python"],
      "frameworks": ["FastAPI"],
      "test_runners": ["pytest"],
      "ci_systems": ["github_actions"]
    }
  },
  "inventory": {
    "source_roots": ["src/"],
    "test_roots": ["tests/"],
    "test_data_dirs": [],
    "coverage_artifacts": ["coverage.xml"],
    "ci_files": [".github/workflows/ci.yml"],
    "benchmark_scripts": [],
    "fuzz_targets": []
  },
  "findings": [
    {
      "id": "TG-001",
      "category": "unit",
      "gap_type": "missing",
      "title": "No test for auth.py",
      "priority_score": 4.2,
      "modifiers_applied": ["CHANGED_NO_COV"],
      "confidence": "high",
      "evidence": { "files": ["src/auth.py"] },
      "rqps": { "risk": 5, "quadrant": "Q1", "pyramid_level": "unit", "size": "small" }
    }
  ],
  "remediation_plan": {
    "now": [{"id": "TG-001", "title": "No test for auth.py", "score": 4.2, "action": "Create test"}],
    "next": [],
    "later": []
  },
  "suggested_test_templates": [
    {"name": "test_auth", "level": "unit", "when_to_use": "missing gap", "template_code": "..."}
  ],
  "pr_checklist": [
    {"item": "TG-001: No test for auth.py", "verified": false, "evidence": ""}
  ],
  "assumptions": ["Coverage reports are from main branch"]
}
```

## `lacuna scan` CLI (contract v1.0)

`cli.py` parses arguments and calls `scan.run_scan()`. The scan never calls a model or the network.

```mermaid
graph LR
    CLI[cli.py<br/>argparse] --> RS[scan.run_scan]
    RS --> RESET[reset_scan_state]
    RS --> FA[step_orchestrator<br/>_execute_full_audit]
    FA --> STORES[(TG / CI / LG stores)]
    STORES --> SCOPE[_scope_findings<br/>--changed / --file]
    SCOPE --> BL[baseline ratchet<br/>.lacuna/baseline.json]
    SCOPE --> FJ[.lacuna/findings.json]
    BL --> GATE[evaluate_gate<br/>exit 0 / 1]
    SCOPE --> HINTS[3-line hints<br/>--max-hints]
```

- The full audit runs stack detection, inventory, static mapping, gap detection, the hosted CI audit, the local gate audit and scoring. Deep checks (DC-) are interactive and not part of the scan.
- `findings.json` is sorted by fingerprint with sorted keys and no timestamps, so repeated scans of one tree are byte-identical.
- Fingerprints (`utils/fingerprint.py`) are the first 12 hex characters of SHA-256 over rule ID, repo-relative path and symbol/test name. `compare_runs` matches on them.
- Only `blocking` findings with `source == "tool"` can fail the gate. A baseline fingerprint that no longer appears also fails it, so the baseline only shrinks.
- Exit codes: 0 clean, 1 gate failure, 2 usage or internal error.
