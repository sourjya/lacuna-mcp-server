# spec-01-server-skeleton: Tasks

## Overview

Set up the FastMCP server skeleton with tool registration pattern, instruction validation, and `.lacuna/` output directory support.

**Development Approach - TDD MANDATORY**

## Tasks

### Phase 1: Core Server

#### Step 1: file_utils - TDD Cycle

**RED**
- [ ] 1.1 Write tests for `ensure_lacuna_dir()` and `detect_code_in_directory()`
  - Test creates `.lacuna/` when missing
  - Test returns existing `.lacuna/` path
  - Test detects Python files
  - Test detects JS/TS files
  - Test returns False for empty directory
  - File: `tests/unit/test_file_utils.py`

**GREEN**
- [ ] 1.2 Implement `utils/file_utils.py`

**REFACTOR**
- [ ] 1.3 Clean up if needed

#### Step 2: instruction_validator - TDD Cycle

**RED**
- [ ] 2.1 Write tests for `validate_instructions_against_tools()` and `generate_tool_documentation()`
  - Test passes when all tools documented
  - Test fails when tool missing from instructions
  - Test generates correct markdown from docstrings
  - File: `tests/unit/test_instruction_validator.py`

**GREEN**
- [ ] 2.2 Implement `validation/instruction_validator.py`

#### Step 3: server.py

- [ ] 3.1 Finalize `server.py` with TOOL_MODULES list, validation call, and main()
- [ ] 3.2 Verify server starts: `uv run python run_server.py` (manual smoke test)

#### Checkpoint: Phase 1 Complete

- [ ] All tests passing
- [ ] `uv run pytest -v` green
- [ ] Changelog updated
- [ ] Changes committed

## Task Status Legend

- `[ ]` = Not started
- `[-]` = In progress
- `[x]` = Completed
