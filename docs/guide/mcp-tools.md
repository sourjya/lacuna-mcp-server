# MCP server tools

[Back to the README](../../README.md) · [Guide index](README.md)

`lacuna-mcp-server` is an [MCP server](https://modelcontextprotocol.io/) that an AI coding agent (Kiro, Cline, Claude Desktop, Cursor, any MCP client) uses to read findings or run a guided 8-phase audit. Setup steps are in [Install](install.md#connect-the-mcp-server).

## Tool profiles

Set `LACUNA_PROFILE` when the server starts:

| Profile | Tools | Use |
|---------|-------|-----|
| `core` (default) | 7 | `scan`, `summary`, `list_findings`, `get_finding`, `explain_rule`, `impact_questions`, `record_impact_answer`. Small surface for everyday agent use; the two impact tools run the guided impact setup (the agent asks, the person answers) |
| `full` | 79 | The complete guided 8-phase audit (listed [below](#full-profile-tools)) |

An unknown value falls back to `core` with a warning.

## Using it

With `core`, ask your agent: *"Use lacuna to scan this project and summarise the findings."*

With `full`, ask: *"Use the lacuna server to audit this project's test quality. Start with `get_test_gap_audit_plan`."* The agent walks the 8 phases, calling tools in sequence:

```mermaid
graph TD
    P1[Phase 1: Project Context] --> P2[Phase 2: Inventory Scan]
    P2 --> P3[Phase 3: Test-to-Code Mapping]
    P3 --> P4[Phase 4: Coverage Analysis]
    P4 --> P5[Phase 5: Gap Detection]
    P5 --> P6[Phase 6: Deep Checks]
    P6 --> P7[Phase 7: CI + Local Gate Audit]
    P7 --> P8[Phase 8: Score + Remediate + Export]

    style P1 fill:#4a9eff,color:#fff
    style P2 fill:#4a9eff,color:#fff
    style P3 fill:#6cb4ee,color:#fff
    style P4 fill:#6cb4ee,color:#fff
    style P5 fill:#f5a623,color:#fff
    style P6 fill:#f5a623,color:#fff
    style P7 fill:#f5a623,color:#fff
    style P8 fill:#7ed321,color:#fff
```

| Phase | What happens | Key tools |
|-------|-------------|-----------|
| 1. Project Context | Detect languages, test runners, CI system. Lock scope. | `detect_project_stack`, `set_project_context` |
| 2. Inventory | Scan source/test files, classify by level and size. | `run_inventory_scan`, `list_test_entries` |
| 3. Mapping | Map test files to source files via naming conventions. | `build_static_test_map` |
| 4. Coverage | Parse Cobertura XML or LCOV reports. Find uncovered code. | `ingest_coverage_report`, `list_uncovered_files` |
| 5. Gap Detection | Classify gaps using R-QPS with evidence. | `detect_gaps`, `list_findings` |
| 6. Deep Checks | Mutation, flakiness, performance, fuzz, isolation analysis. | `analyze_mutation_gaps`, `analyze_flakiness` |
| 7. CI + Local Gates | Hosted CI config and local gate rules (LG-01..06). | `audit_ci_config`, `audit_local_gates` |
| 8. Output | Score findings, build remediation plan, export reports. | `score_all_findings`, `export_audit_report` |

How gaps are classified and scored is in [Detection rules](rules.md).

## Audit modes (full profile)

The server never writes to your codebase in review mode, which is the default.

| Mode | Can read code | Can draft fixes | Can write files |
|------|:---:|:---:|:---:|
| **Review** (default) | Yes | No | No |
| **Suggest** | Yes | Yes (markdown only) | No |
| **Apply** | Yes | Yes | Yes (tests only, plan-first) |

Set via `set_project_context(audit_mode="suggest")`.

## Coverage reports

| Format | Tool | Example command |
|--------|------|----------------|
| Cobertura XML | pytest-cov | `pytest --cov --cov-report=xml` |
| LCOV | Jest/Vitest | `npx jest --coverage --coverageReporters=lcov` |

Format is detected from file content, not extension.

Exported reports land in `.lacuna/`; see [Output files](scan-cli.md#output-files).

## Full profile tools

<details>
<summary>All 79 tools</summary>

**Master Plan**: `get_test_gap_audit_plan`

**Project Context**: `set_project_context`, `get_project_context`, `detect_project_stack`, `validate_project_context_completeness`, `clear_project_context`

**Workflow**: `get_current_phase_status`, `advance_phase`, `follow_audit_plan`, `get_audit_progress`, `execute_full_audit`

**Data Models**: `list_data_models`, `get_data_model_types`

**Inventory**: `run_inventory_scan`, `add_test_entry`, `add_source_entry`, `list_test_entries`, `list_source_entries`, `get_inventory_summary`, `clear_inventory`

**Coverage**: `ingest_coverage_report`, `build_static_test_map`, `get_coverage_summary`, `list_uncovered_files`, `list_weakly_covered_files`, `ingest_per_test_coverage`, `get_tests_covering_file`, `list_incidentally_covered_files`, `get_per_test_coverage_instructions`, `clear_coverage_data`

**Gap Detection**: `detect_gaps`, `add_finding`, `get_finding`, `update_finding`, `delete_finding`, `list_findings`, `clear_findings`

**Scoring**: `score_all_findings`, `get_scoring_weights`, `set_scoring_weights`, `add_modifier_to_finding`, `remove_modifier_from_finding`, `list_priority_modifiers`

**Deep Checks**: `analyze_mutation_gaps`, `analyze_flakiness`, `analyze_performance_gaps`, `analyze_fuzz_property_gaps`, `analyze_data_env_isolation`, `get_mutation_testing_commands`, `get_benchmark_commands`, `get_fuzz_testing_commands`, `get_flakiness_fix_guidance`

**CI Audit**: `audit_ci_config`, `lint_ci_config`, `list_ci_findings`, `get_ci_summary`

**Local Gate Audit**: `audit_local_gates`, `list_local_gate_findings`, `get_local_gate_summary`

**Remediation**: `generate_remediation_plan`, `generate_test_templates`, `generate_pr_checklist`, `add_assumption`, `list_assumptions`

**Export**: `export_audit_report`, `export_findings_json`

**Suggest Mode**: `suggest_test_skeleton`, `suggest_fixture_design`, `suggest_ci_improvements`

**Apply Mode**: `get_apply_plan`, `apply_test_skeleton`

**Run Comparison**: `load_previous_findings`, `compare_runs`, `load_run_history`, `get_trend_report`

**AST Analysis** *(optional, needs the `[ast]` extra)*: `classify_test_by_ast`, `build_ast_test_map`, `detect_test_anti_patterns`, `run_semgrep_rules`

</details>
