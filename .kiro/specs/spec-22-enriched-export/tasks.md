# Spec 22: Enriched Export Schema - Tasks

## Phase 1: Schema Definition

- [ ] Create `models/output_models.py` with `AuditReport`, `RunMetadata`, `InventorySection`, `RemediationTier`, `TestTemplate`, `ChecklistItem` Pydantic models
- [ ] Write tests: model serialization round-trip, required fields validation

## Phase 2: Exporter Expansion

- [ ] Update `_export_audit_report` to collect `detected_stack` from project_context
- [ ] Add `inventory` section from `_inventory_summary`
- [ ] Add `remediation_plan` section (call `_generate_remediation_plan` logic)
- [ ] Add `suggested_test_templates` section (collect from suggest_mode state)
- [ ] Add `pr_checklist` section (collect from remediation_planner)
- [ ] Write tests: full export with all sections populated, export with empty sections

## Phase 3: Markdown Enrichment

- [ ] Add "Detected Stack" section to Markdown output
- [ ] Add "Inventory Summary" section
- [ ] Add "Remediation Plan" tiered tables
- [ ] Add "PR Checklist" section
- [ ] Write tests: Markdown output contains all new sections

## Phase 4: Documentation and Integration

- [ ] Create `docs/architecture/export-schema.md` documenting the full JSON schema
- [ ] Verify `export_findings_json` remains unchanged (findings-only, no new fields)
- [ ] Run full test suite
- [ ] Update CHANGELOG
