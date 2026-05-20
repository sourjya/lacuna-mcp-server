# Spec 21: Priority Modifiers - Tasks

## Phase 1: Model and Constants

- [ ] Add `modifiers_applied: list[str]` field to Finding model in `finding_models.py`
- [ ] Add `PRIORITY_MODIFIERS` dict to `scoring_engine.py`
- [ ] Change `TIER_NOW_THRESHOLD` from 4.0 to 3.5
- [ ] Write tests: model serialization with modifiers, threshold classification at 3.5

## Phase 2: Modifier Application Logic

- [ ] Implement `_apply_modifiers(finding) -> float` in `scoring_engine.py`
- [ ] Update `_score_all_findings` to call `_apply_modifiers` after base score
- [ ] Implement clamping to [1.0, 5.0]
- [ ] Write tests: modifier stacking, clamping at boundaries, no modifiers = unchanged

## Phase 3: Tools

- [ ] Implement `add_modifier_to_finding` tool (validates modifier key, appends to finding)
- [ ] Implement `remove_modifier_from_finding` tool (validates key, removes from finding)
- [ ] Implement `list_priority_modifiers` tool (returns modifier table)
- [ ] Register all three tools in `scoring_engine.py`
- [ ] Add tools to SERVER_INSTRUCTIONS in `server.py`
- [ ] Write tests: invalid modifier rejected, duplicate modifier idempotent

## Phase 4: Integration

- [ ] Update `comprehensive_exporter.py` to include `modifiers_applied` in JSON output
- [ ] Update remediation_planner to use new threshold
- [ ] Run full test suite, verify no regressions
- [ ] Update CHANGELOG
