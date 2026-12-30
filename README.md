# Lacuna MCP Server

**Find the missing pieces in your test suite.**

Lacuna audits codebases for testing gaps: missing, weak, redundant, brittle, slow or misconfigured tests, and CI or local gates that hide failures. It ships two entry points:

- **`lacuna scan`**: a deterministic, model-free CLI for CI pipelines, git hooks and editors. This is the primary interface.
- **`lacuna-mcp-server`**: an [MCP server](https://modelcontextprotocol.io/) that an AI coding agent (Kiro, Cline, Claude Desktop, Cursor, any MCP client) uses to read findings or run a guided 8-phase audit.

Coverage percentages create false confidence. Teams ship code with 80%+ line coverage that still has no negative-path tests on critical logic, flaky tests masking regressions, and gates that swallow failures with `|| true`. Lacuna finds those gaps.

```
                 +--> lacuna scan ---------> .lacuna/findings.json + 3-line hints + exit code
Your repo -------|
                 +--> AI agent --> lacuna-mcp-server --> findings, guided audit, remediation plan
                                      |
                                      +--> reads your codebase (never writes in review mode)
                                      +--> parses coverage reports (Cobertura XML, LCOV)
                                      +--> classifies gaps using R-QPS methodology
```

All processing is local. No data leaves the machine, and `lacuna scan` makes no model or network calls.

## Install

Requires Python 3.12+. Use a virtual environment.

```bash
python -m venv .venv && source .venv/bin/activate
pip install git+https://github.com/sourjya/lacuna-mcp-server.git
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv pip install git+https://github.com/sourjya/lacuna-mcp-server.git
```

Both commands install the `lacuna` and `lacuna-mcp-server` console scripts. For tree-sitter test classification add the `ast` extra:

```bash
pip install "lacuna-mcp-server[ast] @ git+https://github.com/sourjya/lacuna-mcp-server.git"
```

The package is not on PyPI yet; once it is, `pip install lacuna-mcp-server` will work too.

For development, clone and run `uv sync` (see [Development](#development)).

## CLI: `lacuna scan`

```
lacuna scan [DIR] [--changed REF] [--file PATH]
            [--format hints|json] [--max-hints N]
            [--baseline FILE] [--update-baseline]
```

| Flag | Default | What it does |
|------|---------|--------------|
| `DIR` | `.` | Repo root to scan |
| `--changed REF` | off | Keep only findings on files that differ from git `REF` (plus untracked files) |
| `--file PATH` | off | Keep only findings for one file |
| `--format` | `hints` | `hints` prints 3-line hints; `json` prints the findings document |
| `--max-hints N` | `10` | Maximum hints printed (`0` prints none) |
| `--baseline FILE` | `.lacuna/baseline.json` | Baseline of accepted fingerprints |
| `--update-baseline` | off | Drop baseline fingerprints that no longer appear. Never adds one |

### Scan modes

| Mode | Command | Typical use |
|------|---------|-------------|
| Full repo | `lacuna scan` | CI job, first audit |
| Changed files | `lacuna scan --changed origin/main` | Pull-request gate, pre-push hook |
| Single file | `lacuna scan --file src/app/auth.py` | Editor or post-edit hook |

Every mode runs the same audit (stack detection, inventory, test mapping, gap detection, CI audit, local gate audit, scoring) and then filters findings to the scope. Deep checks (mutation, flakiness, fuzz) are interactive and run only through the MCP server.

### Exit codes

| Code | Meaning |
|------|---------|
| `0` | Clean: no new blocking finding, no stale baseline entry |
| `1` | Gate fails: a new blocking finding, or a baseline fingerprint that no longer appears |
| `2` | Usage or internal error |

### Hints

In `hints` format each finding prints three lines, blocking findings first, then by risk and priority:

```
LG-02 misconfigured Makefile:2 [85bd1469f609]
why: The gate hides a failing command with `|| true` or discards its output to /dev/null.
fix: Remove `|| true` and the /dev/null redirect so the gate fails and prints the error.
```

Line 1 is `rule_id gap_type path:line [fingerprint]`. Each line stays under 240 characters. After the hints the scan prints the findings file path, any stale-baseline notice and the count of new blocking findings.

## Contract v1.0

The scan output is a stable contract for tools that consume it.

### `.lacuna/findings.json`

Written on every scan, to `.lacuna/` in the scanned repo. It is deterministic: findings are sorted by fingerprint, keys are sorted and there are no timestamps, so two scans of the same tree are byte-identical. Add `.lacuna/` to your `.gitignore`; commit only the baseline if you use one (for example `!.lacuna/baseline.json`).

```json
{
  "schema_version": "1.0",
  "findings": [
    {
      "fingerprint": "85bd1469f609",
      "rule_id": "LG-02",
      "gap_type": "misconfigured",
      "location": "Makefile:2",
      "why": "The gate hides a failing command ...",
      "fix": "Remove `|| true` and the /dev/null redirect ...",
      "blocking": true,
      "source": "tool",
      "schema_version": "1.0"
    }
  ]
}
```

| Field | Meaning |
|-------|---------|
| `fingerprint` | First 12 hex chars of SHA-256 over rule ID, repo-relative path and symbol/test name. Stable across runs and line moves |
| `rule_id` | Detector rule, e.g. `LG-01`, `lacuna-unmapped-source` |
| `why` | One line: why this is a gap. Never empty |
| `fix` | One line: the concrete fix. Never empty |
| `blocking` | `true` only for deterministic, high-confidence rules. Only blocking findings fail the gate |
| `source` | `tool` (detector) or `model` (added by an agent). A `model` finding is never blocking |
| `location` | Repo-relative `path:line` |

Each entry also keeps the full finding fields (title, risk, priority score, tier, evidence and so on).

### Baseline ratchet

`.lacuna/baseline.json` lists fingerprints you have accepted:

```json
{ "schema_version": "1.0", "fingerprints": ["85bd1469f609"] }
```

A bare JSON list also works. A missing file is an empty baseline.

- A blocking finding whose fingerprint is in the baseline does not fail the scan.
- The baseline only shrinks. When a listed finding is fixed, the scan exits `1` until you remove the stale entry; `--update-baseline` removes it for you.
- `--update-baseline` never adds fingerprints. Accepting a finding is a deliberate human edit.

### Example CI step

```yaml
- run: pip install git+https://github.com/sourjya/lacuna-mcp-server.git
- run: lacuna scan --changed origin/main
```

## Local gate audit

Besides hosted CI files, Lacuna checks the gates developers run locally: Makefiles (`*.mk`), shell scripts, git hooks (`.githooks/`, `.husky/`, `hooks/`), `.ci-config` files, test fixtures and tsconfig files. Every finding is `misconfigured`.

| Rule | Detects | Blocking |
|------|---------|:---:|
| LG-01 | A test/check command piped with no `pipefail`, so the pipe hides its exit code | Yes |
| LG-02 | A lint/type-check/test command ending in `\|\| true` or writing to `/dev/null` | Yes |
| LG-03 | A fixture calling `pytest.skip` inside an `except` around a connection | No |
| LG-04 | A test-count baseline below 80% of the tests counted | No |
| LG-05 | A function-scoped fixture that creates or drops the whole schema | No |
| LG-06 | An app-build tsconfig with no `strict` setting | No |

## MCP server

### Tool profiles

Set `LACUNA_PROFILE` when the server starts:

| Profile | Tools | Use |
|---------|-------|-----|
| `core` (default) | 5 | `scan`, `summary`, `list_findings`, `get_finding`, `explain_rule`. Small surface for everyday agent use |
| `full` | 79 | The complete guided 8-phase audit (listed [below](#full-profile-tools)) |

An unknown value falls back to `core` with a warning.

### Setup

The examples use `uvx`, which installs the server from GitHub on first run. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first.

<details open>
<summary><b>Kiro CLI</b></summary>

```bash
kiro-cli mcp add --name lacuna --command uvx \
  --args "--from git+https://github.com/sourjya/lacuna-mcp-server.git lacuna-mcp-server"
```
</details>

<details>
<summary><b>Kiro IDE, Claude Desktop, Cline, Cursor or any MCP client</b></summary>

Add to your client's MCP config (Kiro: `~/.kiro/settings/mcp.json` or `.kiro/settings/mcp.json`; Claude Desktop: `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/sourjya/lacuna-mcp-server.git",
        "lacuna-mcp-server"
      ],
      "env": { "LACUNA_PROFILE": "core" }
    }
  }
}
```

Set `"LACUNA_PROFILE": "full"` for the guided audit. Restart the client after editing.
</details>

<details>
<summary><b>Local clone</b></summary>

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

### Using it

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

## What gaps does it find?

| Gap Type | What it means | Example |
|----------|--------------|---------|
| **Missing** | No test exists for the code | `src/auth.py` has no test |
| **Weak** | Test exists but assertions are shallow | Checks status 200, never the body |
| **Redundant** | Duplicate coverage | 5 tests all checking the same happy path |
| **Brittle** | Flaky, order-dependent, timing-sensitive | `sleep()`, shared state, retry loops |
| **Slow** | Too slow for its level | Unit test that hits a real database |
| **Misconfigured** | CI or gate setup undermines tests | `make test \| tee log` without `pipefail` |

### R-QPS classification

Every finding is tagged on four dimensions:

| Dimension | What it measures | Scale |
|-----------|-----------------|-------|
| **R**isk | Business impact if this code fails | 1 (cosmetic) to 5 (security/compliance/money) |
| **Q**uadrant | Agile testing quadrant | Q1 to Q4 |
| **P**yramid | Test pyramid level | Unit / Integration / E2E |
| **S**ize | Google test size | Small / Medium / Large |

### Priority scoring

```
priority = 0.30 x risk + 0.20 x usage + 0.15 x complexity + 0.15 x testability + 0.20 x roi
```

| Tier | Score | Action |
|------|-------|--------|
| **NOW** | >= 3.5 | Fix this sprint |
| **NEXT** | >= 2.5 | Schedule next sprint |
| **LATER** | < 2.5 | Backlog |

Weights are configurable via `set_scoring_weights` (full profile).

### Audit modes (full profile)

| Mode | Can read code | Can draft fixes | Can write files |
|------|:---:|:---:|:---:|
| **Review** (default) | Yes | No | No |
| **Suggest** | Yes | Yes (markdown only) | No |
| **Apply** | Yes | Yes | Yes (tests only, plan-first) |

Set via `set_project_context(audit_mode="suggest")`.

### Coverage reports

| Format | Tool | Example command |
|--------|------|----------------|
| Cobertura XML | pytest-cov | `pytest --cov --cov-report=xml` |
| LCOV | Jest/Vitest | `npx jest --coverage --coverageReporters=lcov` |

Format is detected from file content, not extension.

## Output files

All output goes to `.lacuna/` in the scanned repo (gitignore it):

```
.lacuna/
  findings.json                       # lacuna scan, contract v1.0, deterministic
  baseline.json                       # accepted fingerprints (optional, commit this one)
  audit_report_<timestamp>.json/.md   # export_audit_report (full profile)
  findings_<timestamp>.json           # export_findings_json (full profile)
```

`compare_runs` diffs two runs by fingerprint (falling back to title for pre-v1.0 exports): new, resolved and persisting findings.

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

## Development

```bash
git clone https://github.com/sourjya/lacuna-mcp-server.git
cd lacuna-mcp-server
uv sync                 # dev dependencies (pytest, ruff)
uv sync --extra ast     # optional tree-sitter support

uv run pytest           # tests
uv run ruff check lacuna_mcp_server/ tests/
uv run lacuna scan .    # scan this repo
uv run lacuna-mcp-server
```

## Architecture

See [docs/architecture/architecture.md](docs/architecture/architecture.md) for system overview, data flow, state management and the R-QPS methodology.

- `cli.py` / `scan.py`: the `lacuna scan` CLI and contract v1.0 (findings file, hints, baseline, exit codes)
- `core_tools.py`: the 5-tool `core` profile
- `server.py`: MCP server; picks the profile from `LACUNA_PROFILE`
- `tools/`: tool modules following the `register_tools(mcp)` pattern, including `local_gate_auditor.py`
- `models/`: Pydantic models (project, inventory, finding, coverage)
- `utils/`: shared utilities (fingerprints, finding store, export, file ops)
- `rules/`: bundled Semgrep rules for anti-pattern detection
- `validation/`: checks every registered tool is documented in the server instructions

## License

MIT, see [COPYING](COPYING).
