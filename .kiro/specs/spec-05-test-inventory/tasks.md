# spec-05-test-inventory: Tasks

## Phase 1: Models (TDD)

**RED**
- [ ] 1.1 Write tests for TestLevel, TestSize, TestEntry, SourceEntry, InventorySummary
  - File: `tests/unit/test_inventory_models.py`

**GREEN**
- [ ] 1.2 Implement `models/inventory_models.py`

## Phase 2: Tools (TDD)

**RED**
- [ ] 2.1 Write tests for add/list/get/clear tools
- [ ] 2.2 Write tests for run_inventory_scan with tmp_path fixtures
  - File: `tests/unit/test_test_inventory.py`

**GREEN**
- [ ] 2.3 Implement `tools/test_inventory.py`

## Phase 3: Integration

- [ ] 3.1 Update state_collector.py to read from test_inventory
- [ ] 3.2 Add TestLevel, TestSize to data_model_types registry
- [ ] 3.3 Wire into server.py, update instructions
- [ ] 3.4 All tests pass, lint clean, changelog updated, commit
