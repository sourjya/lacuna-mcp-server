# Lacuna MCP Server

**Find the missing pieces in your test suite.**

Lacuna is an [MCP server](https://modelcontextprotocol.io/) that audits codebases for testing gaps. It connects to your AI coding agent (Kiro, Cline, Claude Desktop, Cursor) and walks it through a structured 8-phase audit to find missing, weak, redundant, brittle, slow, or misconfigured tests.

Coverage percentages create false confidence. Teams ship code with 80%+ line coverage that still has no negative-path tests on critical business logic, flaky tests masking real regressions, zero mutation survival checks on payment code, and CI pipelines that silently swallow failures. Lacuna finds those gaps.

```
Developer --> AI Agent --> Lacuna MCP Server --> Findings + Remediation Plan
                              |
                              +--> reads your codebase (never writes in review mode)
                              +--> parses coverage reports (Cobertura XML, LCOV)
                              +--> classifies gaps using R-QPS methodology
                              +--> exports JSON + Markdown to .lacuna/
```

## Quick Start

### Prerequisites

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) (includes `uvx`):
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Install (pick one)

No cloning needed. The server installs automatically from GitHub on first run.

<details open>
<summary><b>Kiro CLI (one command)</b></summary>

```bash
kiro-cli mcp add --name lacuna --command uvx \
  --args "--from git+https://github.com/sourjya/lacuna-mcp-server.git lacuna-mcp-server"
```
</details>

<details>
<summary><b>Kiro IDE</b></summary>

**Option A** - Use the `/mcp` slash command in chat:
```
/mcp add
```
Then select "lacuna" from the list (if your org has a registry), or:

**Option B** - Edit the config file directly:

Open `~/.kiro/settings/mcp.json` (global) or `.kiro/settings/mcp.json` (workspace) and add:

```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/sourjya/lacuna-mcp-server.git",
        "lacuna-mcp-server"
      ]
    }
  }
}
```

Restart Kiro. The server loads automatically. Verify with `/mcp list` in chat.
</details>

<details>
<summary><b>Claude Desktop</b></summary>

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/sourjya/lacuna-mcp-server.git",
        "lacuna-mcp-server"
      ]
    }
  }
}
```
</details>

<details>
<summary><b>Cline / Cursor / any MCP client</b></summary>

Add to your MCP settings:

```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/sourjya/lacuna-mcp-server.git",
        "lacuna-mcp-server"
      ]
    }
  }
}
```
</details>

<details>
<summary><b>Local development (cloned repo)</b></summary>

```bash
git clone https://github.com/sourjya/lacuna-mcp-server.git
cd lacuna-mcp-server
uv sync
```

Then use this MCP config:
```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uv",
      "args": ["--directory", "/path/to/lacuna-mcp-server", "run", "lacuna-mcp-server"]
    }
  }
}
```
</details>

### Run an audit

Once connected, tell your AI agent:

> "Use the lacuna server to audit this project's test quality. Start with `get_test_gap_audit_plan`."

The agent will walk through the 8-phase workflow automatically, calling tools in sequence.

## How It Works

Lacuna steers the LLM through a structured audit - the same way [threat-modeling-mcp-server](https://github.com/aws/threat-modeling-mcp-server) steers through STRIDE phases, but for testing gaps instead of security threats.

```mermaid
graph TD
    P1[Phase 1: Project Context] --> P2[Phase 2: Inventory Scan]
    P2 --> P3[Phase 3: Test-to-Code Mapping]
    P3 --> P4[Phase 4: Coverage Analysis]
    P4 --> P5[Phase 5: Gap Detection]
    P5 --> P6[Phase 6: Deep Checks]
    P6 --> P7[Phase 7: CI Audit]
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
| 2. Inventory | Scan all source/test files, classify by level and size. | `run_inventory_scan`, `list_test_entries` |
| 3. Mapping | Map test files to source files via naming conventions. | `build_static_test_map` |
| 4. Coverage | Parse Cobertura XML or LCOV reports. Find uncovered code. | `ingest_coverage_report`, `list_uncovered_files` |
| 5. Gap Detection | Classify gaps using R-QPS framework with evidence. | `detect_gaps`, `list_findings` |
| 6. Deep Checks | Mutation, flakiness, performance, fuzz, isolation analysis. | `analyze_mutation_gaps`, `analyze_flakiness` |
| 7. CI Audit | Check CI config for matrix, artifacts, fail-fast, coverage. | `audit_ci_config` |
| 8. Output | Score findings, generate remediation plan, export reports. | `score_all_findings`, `export_audit_report` |

## What Gaps Does It Find?

Every finding is classified by **gap type**:

| Gap Type | What it means | Example |
|----------|--------------|---------|
| **Missing** | No test exists for the code | `src/auth.py` has zero test coverage |
| **Weak** | Test exists but assertions are shallow | Tests check status 200 but never validate response body |
| **Redundant** | Duplicate coverage, wasted effort | 5 tests all checking the same happy path |
| **Brittle** | Flaky, order-dependent, timing-sensitive | Tests with `sleep()`, shared state, retry loops |
| **Slow** | Unreasonably slow for its level | Unit test that takes 30 seconds due to real DB calls |
| **Misconfigured** | CI/config issue undermining test value | CI runs tests but doesn't fail the build on failure |

## R-QPS Classification

There is no STRIDE equivalent for testing. Lacuna uses **R-QPS** - a composite methodology that tags every finding across four dimensions:

| Dimension | What it measures | Scale |
|-----------|-----------------|-------|
| **R**isk | Business impact if this code fails | 1 (cosmetic) to 5 (security/compliance/money) |
| **Q**uadrant | Agile testing quadrant | Q1 (tech/dev) to Q4 (tech/critique) |
| **P**yramid | Test pyramid level | Unit / Integration / E2E |
| **S**ize | Google test size | Small (no I/O) / Medium (localhost) / Large (external) |

## Priority Scoring

Findings are scored with a weighted formula to determine remediation order:

```
priority = 0.30 x risk + 0.20 x usage + 0.15 x complexity + 0.15 x testability + 0.20 x roi
```

| Tier | Score | Action |
|------|-------|--------|
| **NOW** | >= 4.0 | Fix this sprint |
| **NEXT** | >= 2.5 | Schedule next sprint |
| **LATER** | < 2.5 | Backlog |

Weights are configurable via `set_scoring_weights`.

## Three Modes

| Mode | Can read code | Can draft fixes | Can write files |
|------|:---:|:---:|:---:|
| **Review** (default) | Yes | No | No |
| **Suggest** | Yes | Yes (markdown only) | No |
| **Apply** | Yes | Yes | Yes (tests only, plan-first) |

Set the mode via `set_project_context(audit_mode="suggest")`.

## Output

Reports are exported to `.lacuna/` with timestamps:

```
.lacuna/
  audit_report_20260417_143000.json    # Machine-readable, full report
  audit_report_20260417_143000.md      # Human-readable markdown
  findings_20260417_143000.json        # Findings-only for CI diffing
```

Use `compare_runs` to diff findings between audit runs - see what's new, what's resolved, and what persists.

## Coverage Report Support

| Format | Tool | Example command |
|--------|------|----------------|
| Cobertura XML | pytest-cov | `pytest --cov --cov-report=xml` |
| LCOV | Jest/Vitest | `npx jest --coverage --coverageReporters=lcov` |

Format is auto-detected from file content, not extension.

## 76 Tools

<details>
<summary>Full tool list</summary>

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

**Remediation**: `generate_remediation_plan`, `generate_test_templates`, `generate_pr_checklist`, `add_assumption`, `list_assumptions`

**Export**: `export_audit_report`, `export_findings_json`

**Suggest Mode**: `suggest_test_skeleton`, `suggest_fixture_design`, `suggest_ci_improvements`

**Apply Mode**: `get_apply_plan`, `apply_test_skeleton`

**Run Comparison**: `load_previous_findings`, `compare_runs`, `load_run_history`, `get_trend_report`

**AST Analysis** *(optional — requires `[ast]` extras)*: `classify_test_by_ast`, `build_ast_test_map`, `detect_test_anti_patterns`, `run_semgrep_rules`

</details>

## Development

```bash
# Install dev dependencies
uv sync

# Install with AST analysis support (tree-sitter)
uv sync --extra ast

# Run tests (411 tests)
uv run pytest -v

# Lint
uv run ruff check lacuna_mcp_server/ tests/

# Run the server directly
uv run python run_server.py
```

## Architecture

See [docs/architecture/architecture.md](docs/architecture/architecture.md) for detailed diagrams covering system overview, data flow, state management, and the R-QPS methodology.

The codebase is organized as:
- `models/` - 4 Pydantic model files (project, inventory, finding, coverage)
- `tools/` - 15 tool modules following the `register_tools(mcp)` pattern
- `utils/` - 6 shared utilities (file ops, state collection, export, ID generation, finding store, test skeleton)
- `rules/` - Bundled Semgrep YAML rules for anti-pattern detection
- `validation/` - instruction validator for tool/docs drift detection

## License

MIT - see [COPYING](COPYING).
