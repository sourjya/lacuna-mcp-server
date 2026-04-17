# spec-05-test-inventory: Design

## Architecture

```
lacuna_mcp_server/
├── models/
│   └── inventory_models.py     # TestLevel, TestSize, TestEntry, SourceEntry, InventorySummary
└── tools/
    └── test_inventory.py       # 7 MCP tools + scan logic
```

## models/inventory_models.py

```python
class TestLevel(str, Enum):
    UNIT = "unit"
    INTEGRATION = "integration"
    E2E = "e2e"
    PERFORMANCE = "performance"
    FUZZ = "fuzz"
    PROPERTY = "property"
    SMOKE = "smoke"
    REGRESSION = "regression"
    OTHER = "other"

class TestSize(str, Enum):
    SMALL = "small"       # No I/O, no network - fast, hermetic
    MEDIUM = "medium"     # May use localhost, containers, tmp files
    LARGE = "large"       # External services, browsers, full stack

class TestEntry(BaseModel):
    id: str
    file_path: str
    test_name: str
    level: TestLevel
    size: TestSize
    framework: str = ""
    tags: list[str] = []
    estimated_runtime_ms: int | None = None

class SourceEntry(BaseModel):
    id: str
    file_path: str
    language: Language
    line_count: int = 0
    complexity_score: float | None = None
    is_generated: bool = False

class InventorySummary(BaseModel):
    source_roots: list[str] = []
    test_roots: list[str] = []
    test_data_dirs: list[str] = []
    coverage_artifacts: list[str] = []
    ci_files: list[str] = []
    benchmark_files: list[str] = []
    fuzz_targets: list[str] = []
    total_source_files: int = 0
    total_test_files: int = 0
    tests_by_level: dict[str, int] = {}
    tests_by_size: dict[str, int] = {}
```

## tools/test_inventory.py

### Global State

```python
_test_entries: dict[str, TestEntry] = {}
_source_entries: dict[str, SourceEntry] = {}
_inventory_summary: InventorySummary = InventorySummary()
_next_test_id: int = 1
_next_source_id: int = 1
```

### Scan Logic

`run_inventory_scan(directory)`:
1. Walk directory tree (respecting paths_excluded from project context)
2. Classify files as source or test based on path patterns
3. Detect test level from directory names (unit/, integration/, e2e/)
4. Default test size to SMALL for unit, MEDIUM for integration, LARGE for e2e
5. Find CI files, coverage artifacts, benchmarks, fuzz targets
6. Populate _test_entries, _source_entries, _inventory_summary

### Classification Heuristics

Test file detection (by path pattern):
- `test_*.py`, `*_test.py`, `tests/` directory
- `*.test.js`, `*.test.ts`, `*.spec.js`, `*.spec.ts`, `__tests__/`
- `*_test.go`, `*_test.rs`

Level detection (by directory name):
- `unit/` -> UNIT
- `integration/` -> INTEGRATION
- `e2e/`, `end-to-end/`, `acceptance/` -> E2E
- `perf/`, `benchmark/` -> PERFORMANCE
- `fuzz/` -> FUZZ
- Default: UNIT

### Tools

| Tool | Args | Returns |
|------|------|---------|
| `run_inventory_scan` | `directory: str = "."` | Markdown summary of scan results |
| `add_test_entry` | file_path, test_name, level, size, framework | Confirmation with ID |
| `add_source_entry` | file_path, language, line_count | Confirmation with ID |
| `list_test_entries` | level?, size? | Markdown list |
| `list_source_entries` | language? | Markdown list |
| `get_inventory_summary` | None | Markdown summary |
| `clear_inventory` | None | Confirmation |

## Integration with state_collector

Update `_collect_inventory()` in state_collector.py to read from test_inventory module:
```python
def _collect_inventory():
    from lacuna_mcp_server.tools.test_inventory import _test_entries, _source_entries
    return {"source_count": len(_source_entries), "test_count": len(_test_entries)}
```

## Integration with data_model_types

Add TestLevel and TestSize to _MODEL_REGISTRY.
