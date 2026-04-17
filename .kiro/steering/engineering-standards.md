---
inclusion: always
---

# Engineering Execution Standards

## Runtime and Environment

- **Language**: Python 3.12+
- **Framework**: FastMCP (`mcp[cli]` SDK)
- **Dependencies**: uv with pyproject.toml (never pip, never requirements.txt)
- **Linting**: ruff
- **Type checking**: pyright or mypy (optional, add when complexity warrants)
- **Testing**: pytest with pytest-asyncio
- **Data models**: Pydantic v2

## Project Structure

```
lacuna_mcp_server/
├── __init__.py
├── server.py                    # FastMCP server, tool registration, instructions
├── models/                      # Pydantic data models
│   ├── project_models.py        # ProjectContext, StackDetection
│   ├── inventory_models.py      # TestEntry, SourceEntry, InventorySummary
│   ├── finding_models.py        # Finding, GapType, Evidence, RQPSTags
│   ├── scoring_models.py        # PriorityScore, ScoreWeights
│   └── output_models.py         # AuditReport, RemediationPlan
├── tools/                       # MCP tool modules (register_tools pattern)
│   ├── audit_plan.py            # Master plan generation
│   ├── project_context.py       # Stack detection, scope lock
│   ├── test_inventory.py        # Enumerate tests, sources, CI
│   ├── coverage_analyzer.py     # Coverage report parsing, mapping
│   ├── gap_detector.py          # R-QPS gap classification
│   ├── deep_checks.py           # Mutation, flakiness, perf, fuzz analysis
│   ├── ci_auditor.py            # CI pipeline analysis
│   ├── scoring_engine.py        # Priority scoring
│   ├── remediation_planner.py   # Fix suggestions, templates, assumptions
│   ├── step_orchestrator.py     # Phase guidance, completion tracking
│   └── data_model_types.py      # Enum/type lookups
├── utils/
│   ├── file_utils.py            # File discovery, language detection
│   ├── state_collector.py       # Aggregate state for progress detection
│   └── comprehensive_exporter.py # JSON + Markdown export
└── validation/
    ├── enum_validator.py
    └── instruction_validator.py

tests/
├── unit/
│   ├── test_models.py
│   ├── test_step_orchestrator.py
│   └── test_scoring.py
├── integration/
│   └── test_server.py
└── conftest.py
```

## Code Organization

### Module Pattern - register_tools

Every tool module exports a `register_tools(mcp)` function:

```python
def register_tools(mcp):
    @mcp.tool()
    async def my_tool(ctx: Context, param: str) -> str:
        """Tool description for LLM."""
        ...
```

### Global State Pattern

Each tool module owns its own global state dict/list:

```python
# Module-level state
findings: Dict[str, Finding] = {}
```

State is in-memory only. Export to `.lacuna/` on demand.

### Folder Organization Principles - MANDATORY

- **Layer first, domain second** for the server package
- Group by domain when a layer has 5+ files
- `utils/` is for truly cross-cutting concerns, not a dumping ground
- `models/` holds all Pydantic models, grouped by domain
- `tools/` holds all MCP tool modules, one per concern
- `validation/` holds input validation helpers

### Shared vs Feature-Scoped - Graduation Policy

1. First use: lives inside the tool module
2. Second module needs it: move to `utils/`
3. Never preemptively put code in `utils/`

## Reusable Component Architecture - MANDATORY

Before building any new module, think reuse-first. Search before building. Identify the generic core. Design for reuse, place locally.

## Centralized Configuration & Constants - MANDATORY

- All enums live in `models/` files
- All scoring weights and thresholds are named constants, not magic numbers
- Phase definitions live in `step_orchestrator.py`

## Test Folder Organization - STRICT

```
tests/
├── unit/           # No I/O, no network - fast, hermetic
├── integration/    # Tests that start the MCP server
└── conftest.py     # Shared fixtures
```

## Task-First Discipline - MANDATORY

No code without a task list. Specs live in `.kiro/specs/`.

## Test-Driven Development (TDD) - MANDATORY

RED -> GREEN -> REFACTOR. Never write implementation before tests.

## Documentation Requirements

- All modules, classes, and functions must have docstrings
- Comments explain intent and "why", not syntax
- Changelog updated before every meaningful commit

## Security Requirements

- No credentials in source control
- Server is read-only by default (review mode)
- All file paths validated against project root - no path traversal
- MCP server logs to stderr, never stdout (stdout is JSON-RPC)

## Error Handling Standards - MANDATORY

- Never silently ignore errors
- Use specific error types
- Error messages include context
- Tool functions return error strings, never raise to the MCP client

## Performance Guidelines

- Coverage report parsing should handle files up to 50MB
- Tool responses capped at ~100KB
- Inventory scans respect `.gitignore` patterns

## Permission Boundaries - MANDATORY

### Always Allowed
- Read any file in the repository
- Parse coverage/test reports
- Run linting and tests

### Ask First
- Adding dependencies
- Changing CI configuration

### Never
- Commit secrets
- Modify production code in review mode
- Force push to main

## Consistency - Match Existing Patterns - MANDATORY

Follow the `register_tools` pattern. Follow the Pydantic model pattern. Match the threat-modeling-mcp-server's conventions.

## Change Scope Discipline - MANDATORY

Minimal changes. No drive-by refactors. No unsolicited improvements.

## Commit Discipline

- Commit at meaningful milestones
- Conventional Commits format
- Update changelog for behavior/structure changes

## Changelog Rolling Policy

- `docs/changelogs/CHANGELOG.md` stays under 500 lines
- Roll over when exceeded
