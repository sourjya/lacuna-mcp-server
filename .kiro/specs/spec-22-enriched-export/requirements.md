# Spec 22: Enriched Export Schema

## Overview

Expand the JSON export schema to include six top-level objects as defined in the product direction paper: `run_metadata` (with detected stack), `inventory`, `findings`, `remediation_plan`, `suggested_test_templates`, and `pr_checklist`.

## User Stories

1. **As a CI pipeline consumer**, I want `run_metadata` to include the detected stack (languages, frameworks, test runners, CI systems), so that downstream tools can filter findings by technology.
   - AC: `run_metadata.detected_stack` contains `languages`, `frameworks`, `test_runners`, `ci_systems` arrays.

2. **As a dashboard consumer**, I want an `inventory` section in the export, so that I can see source roots, test roots, coverage artifacts, and CI files without re-scanning.
   - AC: `inventory` top-level object includes `source_roots`, `test_roots`, `test_data_dirs`, `coverage_artifacts`, `ci_files`, `benchmark_scripts`, `fuzz_targets`.

3. **As a developer**, I want `remediation_plan` as a top-level object with tiered tasks, so that I can import it into project management tools.
   - AC: `remediation_plan` contains `now`, `next`, `later` arrays, each with `goal`, `tasks`, `estimated_effort`, `owner_hint`.

4. **As a developer**, I want `suggested_test_templates` in the export, so that I can copy-paste ready-to-adapt test skeletons.
   - AC: `suggested_test_templates` is an array of `{name, level, when_to_use, template_code}`.

5. **As a PR reviewer**, I want `pr_checklist` in the export, so that I can verify standard items without re-running the audit.
   - AC: `pr_checklist` is an array of `{item, verified, evidence}` objects.

## Non-Functional Requirements

- Backward compatible: old consumers that only read `findings` still work.
- JSON schema is documented in `docs/architecture/export-schema.md`.
- Export size stays under 1MB for typical projects (< 500 findings).

## Out of Scope

- JSON Schema validation file (future spec).
- Versioned schema migrations.
