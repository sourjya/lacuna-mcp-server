# spec-03-step-orchestrator: Design

## Architecture

```
lacuna_mcp_server/
├── tools/
│   └── step_orchestrator.py    # Phase definitions, guidance, tracking
└── utils/
    └── state_collector.py      # Aggregate state from all modules
```

## Phase Definitions

```python
PHASES = {
    1: "Project Context & Scope Lock",
    2: "Test & Source Inventory",
    3: "Static Test-to-Code Mapping",
    4: "Dynamic Coverage Analysis",
    5: "Gap Detection & Classification",
    6: "Targeted Deep Checks",
    7: "CI Orchestration Audit",
    8: "Scoring, Remediation & Output",
}
```

## tools/step_orchestrator.py

### Global State

```python
phase_completion: dict[int | float, float] = {phase: 0.0 for phase in PHASES}
current_phase: int = 1
```

### Phase Completion Auto-Detection

`detect_phase_completion()` uses lazy imports to check global state in other modules:

| Phase | Complete when |
|-------|-------------|
| 1 | ProjectContext has description + at least 1 language |
| 2 | Inventory has > 0 source entries and > 0 test entries |
| 3 | Coverage data has > 0 test-to-code mappings |
| 4 | Coverage data has coverage stats |
| 5 | Findings count > 0 |
| 6 | Deep check findings exist |
| 7 | CI findings exist |
| 8 | Remediation plan exists |

### Tools

| Tool | Returns |
|------|---------|
| `get_phase_1_guidance` through `get_phase_8_guidance` | Markdown guidance for that phase |
| `get_current_phase_status` | Dict with phase info + completion % |
| `advance_phase` | Marks current complete, returns next guidance |
| `follow_audit_plan` | Guidance for current or specified phase |
| `get_audit_progress` | Markdown progress report with all phases |

## utils/state_collector.py

```python
def get_state_summary() -> dict:
    """Aggregate state from all tool modules for progress detection."""
```

Returns counts of: project context fields, inventory entries, coverage data, findings, deep checks, CI findings, remediation items.

## Phase Guidance Template

Each phase guidance includes:
1. Objective (1-2 sentences)
2. Steps (numbered, concrete)
3. Tools to Use (exact tool names)
4. Expected Outputs (what should exist when done)
5. Next Steps (which phase comes next)
