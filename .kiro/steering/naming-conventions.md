---
inclusion: auto
description: File naming conventions for test files and source code organization
---

# File Naming Conventions

## Test Files Must Mirror Source File Names

### Python

| Source file | Test file |
|---|---|
| `lacuna_mcp_server/tools/gap_detector.py` | `tests/unit/test_gap_detector.py` |
| `lacuna_mcp_server/models/finding_models.py` | `tests/unit/test_finding_models.py` |
| `lacuna_mcp_server/utils/file_utils.py` | `tests/unit/test_file_utils.py` |

### Rules

- snake_case for all filenames
- Test files use `test_` prefix (pytest convention)
- Test directory structure mirrors source directory structure
- Integration tests use descriptive names (e.g., `test_server_integration.py`)
