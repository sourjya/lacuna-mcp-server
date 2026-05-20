# Spec 25: CI Linter Integration - Design

## Architecture

Extends `ci_auditor.py` with a new internal function `_run_ci_linters()` and a new tool `lint_ci_config`.

## Linter Dispatch

```python
CI_LINTERS = {
    "github_actions": {
        "binary": "actionlint",
        "args": ["-format", "{{json .}}"],
        "target_pattern": ".github/workflows/*.yml",
    },
    "gitlab": {
        "binary": "glab",
        "args": ["ci", "lint"],
        "target_pattern": ".gitlab-ci.yml",
    },
    "circleci": {
        "binary": "circleci",
        "args": ["config", "validate"],
        "target_pattern": ".circleci/config.yml",
    },
}
```

## Execution Flow

```
1. Detect CI system from ProjectContext
2. Look up linter config from CI_LINTERS
3. Check if binary exists (shutil.which)
4. If missing: return "linter unavailable" message, no finding raised
5. If present: invoke subprocess with 30s timeout
6. Parse output (JSON for actionlint, text for others)
7. Convert each issue to a Finding with gap_type=Misconfigured, prefix CI-
8. Store in ci_auditor's FindingStore
```

## Output Parsing

### actionlint (JSON)

```json
[
  {"message": "...", "filepath": "...", "line": 10, "column": 5, "kind": "expression"}
]
```

### glab ci lint (text)

```
Syntax is correct
```
or
```
Error: jobs:build:script config should be a string or a nested array of strings
```

### circleci config validate (text)

```
Config file at .circleci/config.yml is valid.
```
or
```
Error: ...
```

## Tool

### `lint_ci_config`

```python
async def lint_ci_config(ctx: Context) -> str:
    """Run external CI linters (actionlint, glab ci lint, circleci config validate).
    
    Requires the linter binary to be installed. Skips gracefully if unavailable.
    Findings are stored as CI- prefixed entries in the CI findings store.
    """
```

Returns a summary: which linters ran, how many issues found, or "binary not found" messages.

## Integration

- `audit_ci_config` (existing tool) continues to do structural YAML analysis.
- `lint_ci_config` (new tool) does external linter validation.
- Both write to the same CI FindingStore.
- The LLM calls both during Phase 7.
