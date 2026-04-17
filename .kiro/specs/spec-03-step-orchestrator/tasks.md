# spec-03-step-orchestrator: Tasks

## Overview

Implement the step orchestrator for phased audit workflow with guidance, tracking, and auto-detection.

**Development Approach - TDD MANDATORY**

## Tasks

### Phase 1: State Collector

#### Step 1: state_collector.py - TDD Cycle

**RED**
- [ ] 1.1 Write tests for `get_state_summary()`
  - Test returns correct structure with all zero counts
  - Test reflects project context state
  - File: `tests/unit/test_state_collector.py`

**GREEN**
- [ ] 1.2 Implement `utils/state_collector.py`

### Phase 2: Step Orchestrator

#### Step 2: Phase definitions and guidance - TDD Cycle

**RED**
- [ ] 2.1 Write tests for phase guidance
  - Test PHASES dict has 8 entries
  - Test `get_phase_guidance(n)` returns markdown with required sections
  - Test unknown phase returns fallback
  - File: `tests/unit/test_step_orchestrator.py`

**GREEN**
- [ ] 2.2 Implement phase definitions and `get_phase_guidance()` in `tools/step_orchestrator.py`

#### Step 3: Completion tracking - TDD Cycle

**RED**
- [ ] 3.1 Write tests for completion detection and phase advancement
  - Test `detect_phase_completion()` marks phase 1 complete when context set
  - Test `get_current_phase_auto()` returns first incomplete phase
  - Test `advance_phase` moves to next phase
  - Test cannot advance past phase 8
  - File: `tests/unit/test_step_orchestrator.py` (append)

**GREEN**
- [ ] 3.2 Implement completion detection and advancement logic

#### Step 4: Register tools and wire up

- [ ] 4.1 Implement `register_tools(mcp)` with all orchestrator tools
- [ ] 4.2 Import and register in server.py
- [ ] 4.3 Update SERVER_INSTRUCTIONS
- [ ] 4.4 Run instruction validator

#### Checkpoint: Phase 2 Complete

- [ ] All tests passing
- [ ] Changelog updated
- [ ] Changes committed
