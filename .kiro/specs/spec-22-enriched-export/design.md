# Spec 22: Enriched Export Schema - Design

## JSON Schema

```json
{
  "run_metadata": {
    "schema_version": "2.0",
    "timestamp": "2026-05-20T12:00:00Z",
    "total_findings": 12,
    "audit_mode": "review",
    "detected_stack": {
      "languages": ["python"],
      "frameworks": ["fastapi"],
      "test_runners": ["pytest"],
      "ci_systems": ["github_actions"]
    }
  },
  "inventory": {
    "source_roots": ["src/"],
    "test_roots": ["tests/"],
    "test_data_dirs": ["tests/fixtures/"],
    "coverage_artifacts": ["coverage.xml"],
    "ci_files": [".github/workflows/ci.yml"],
    "benchmark_scripts": [],
    "fuzz_targets": []
  },
  "findings": [ /* existing Finding.model_dump() */ ],
  "remediation_plan": {
    "now": [{"goal": "...", "tasks": ["..."], "estimated_effort": "S", "owner_hint": "backend"}],
    "next": [],
    "later": []
  },
  "suggested_test_templates": [
    {"name": "test_auth_negative", "level": "unit", "when_to_use": "Auth path missing negative tests", "template_code": "..."}
  ],
  "pr_checklist": [
    {"item": "Changed code has at least one direct test", "verified": true, "evidence": "tests/test_auth.py covers auth.py"}
  ]
}
```

## Implementation

### Changes to `comprehensive_exporter.py`

The `_export_audit_report` function is expanded to collect data from:
- `project_context` module: `_project_context` for detected stack
- `test_inventory` module: `_inventory_summary` for inventory section
- `remediation_planner` module: `_generate_remediation_plan` output for plan tiers
- `suggest_mode` module: template generation for `suggested_test_templates`
- `remediation_planner` module: `_generate_pr_checklist` output for checklist

All imports remain deferred (inside function body) to avoid circular deps.

### New output model (optional, in `models/output_models.py`)

A Pydantic model for the full export schema, used for serialization and documentation. Not strictly required (dict construction works) but improves type safety.

## Markdown Report Changes

The Markdown report gains new sections:
- "## Detected Stack" after the header
- "## Inventory Summary" before findings
- "## Remediation Plan" with tiered tables
- "## PR Checklist" at the end
