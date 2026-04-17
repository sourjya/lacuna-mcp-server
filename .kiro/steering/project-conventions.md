---
inclusion: always
---

# Project-Specific Conventions

## Character Encoding - STRICT

**Never use em dashes, en dashes, or other Unicode special punctuation anywhere in the project.**

- No em dash (U+2014) - use ` - ` (space-hyphen-space) instead
- No en dash (U+2013) - use `-` (hyphen) instead
- No curly/smart quotes - use straight quotes `"` and `'`

## Git and Terminal Workflow

Always use the standard git scripts in `scripts/` which pipe output through `tee` to `logs/`.

## Domain Constants Strategy

**Rule: All domain constants live in Pydantic Enum classes in `models/` - never inline in tool files.**

## Testing Execution

- Always stream test output: `pytest -v --tb=short`
- Both positive AND negative test cases required

## Code Style

- Python 3.12+ features allowed (match statements, type unions with `|`)
- Use `datetime.now(timezone.utc)` - never `datetime.utcnow()`
- Use Pydantic `Field(description=...)` for all model fields
- MCP server: ALL logging to `stderr` via loguru, NEVER `stdout`
- Use `async def` for all MCP tool handlers

## Dependency Management

- **uv only** - never pip, never poetry, never requirements.txt
- Add deps: `uv add <package>`
- Lockfile: `uv.lock` (committed)
- Dev deps: `uv add --dev <package>`

## MCP Server Development

- Use `mcp[cli]` SDK with `FastMCP`
- Tool descriptions are prompts for the LLM, not documentation for humans
- Cap tool response sizes at ~100KB
- Use `InMemoryTransport` for integration tests if needed

## Output Directory

- All audit outputs go to `.lacuna/` in the project root
- `.lacuna/` is gitignored by default in target projects
- Filenames include timestamps: `audit_report_20260417_134500.json`

## Architecture Decisions

- ADRs required before major implementations - store in `docs/decisions/`

## Command Output Logging - MANDATORY

ALL commands that produce output MUST be logged to `logs/` using `tee`.
