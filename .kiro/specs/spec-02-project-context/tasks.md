# spec-02-project-context: Tasks

## Overview

Implement project context models and tools for Phase 1 of the audit workflow.

**Development Approach - TDD MANDATORY**

## Tasks

### Phase 1: Models

#### Step 1: project_models.py - TDD Cycle

**RED**
- [ ] 1.1 Write tests for all enums and ProjectContext model
  - Test Language enum values
  - Test TestRunner enum values
  - Test CISystem enum values
  - Test AuditMode enum values
  - Test ProjectContext defaults
  - Test ProjectContext with all fields set
  - File: `tests/unit/test_project_models.py`

**GREEN**
- [ ] 1.2 Implement `models/project_models.py`

### Phase 2: Tools

#### Step 2: project_context.py - TDD Cycle

**RED**
- [ ] 2.1 Write tests for set/get/clear/validate tools
  - Test set_project_context sets all fields
  - Test set_project_context validates enum values
  - Test get_project_context returns markdown
  - Test clear_project_context resets state
  - Test validate returns missing fields
  - Test validate passes when complete
  - File: `tests/unit/test_project_context.py`

**GREEN**
- [ ] 2.2 Implement `tools/project_context.py` with register_tools(mcp)

#### Step 3: detect_project_stack - TDD Cycle

**RED**
- [ ] 3.1 Write tests for stack detection
  - Test detects Python from pyproject.toml
  - Test detects JS from package.json
  - Test detects pytest from pytest.ini
  - Test detects GitHub Actions from .github/workflows/
  - Test handles empty directory
  - File: `tests/unit/test_project_context.py` (append)

**GREEN**
- [ ] 3.2 Implement detect_project_stack in project_context.py

#### Step 4: Wire into server.py

- [ ] 4.1 Import and register project_context module in server.py
- [ ] 4.2 Update SERVER_INSTRUCTIONS with new tools
- [ ] 4.3 Run instruction validator

#### Checkpoint: Phase 2 Complete

- [ ] All tests passing
- [ ] Changelog updated
- [ ] Changes committed
