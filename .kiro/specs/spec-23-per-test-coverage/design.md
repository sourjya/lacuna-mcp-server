# Spec 23: Per-Test Dynamic Coverage Context - Design

## Architecture

Per-test coverage is an enhancement to the existing `coverage_analyzer.py` module. It adds a new data structure and tools alongside the existing file-level coverage.

## Data Model

### New model in `coverage_models.py`

```python
class PerTestCoverage(BaseModel):
    """Per-test line attribution from dynamic context coverage."""
    test_function: str = Field(description="Fully qualified test function name")
    covered_files: dict[str, list[int]] = Field(
        description="Map of source file path -> list of line numbers covered by this test"
    )

class PerTestStore(BaseModel):
    """Aggregate per-test coverage data."""
    entries: list[PerTestCoverage] = Field(default_factory=list)
    file_to_tests: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Reverse index: source file -> list of test functions covering it"
    )
```

## Module State

```python
# In coverage_analyzer.py
_per_test_data: dict[str, PerTestCoverage] = {}  # test_function -> PerTestCoverage
_file_to_tests: dict[str, list[str]] = {}  # source_file -> [test_functions]
```

## Coverage.py JSON Format (input)

coverage.py with `--cov-context=test_function` produces:

```json
{
  "contexts": {
    "tests/test_auth.py::test_login_success": {
      "src/auth.py": [10, 11, 12, 15, 20],
      "src/db.py": [5, 6]
    }
  }
}
```

## Tools

### `ingest_per_test_coverage`

```python
async def ingest_per_test_coverage(ctx: Context, report_path: str) -> str:
    """Parse a coverage.py JSON report with dynamic contexts."""
```

Parses the JSON, builds both forward (test -> files) and reverse (file -> tests) indexes.

### `get_tests_covering_file`

```python
async def get_tests_covering_file(ctx: Context, file_path: str) -> str:
    """Return which test functions cover a given source file."""
```

### `list_incidentally_covered_files`

```python
async def list_incidentally_covered_files(ctx: Context) -> str:
    """Find files covered only by tests that don't target them."""
```

Uses the static test-to-source map to determine "targeting". If a file is covered but no test in its mapped set covers it, the coverage is incidental.

### `get_per_test_coverage_instructions`

```python
async def get_per_test_coverage_instructions(ctx: Context) -> str:
    """Return language-specific commands for generating per-test coverage."""
```

Returns instructions based on detected stack (Python: `pytest --cov --cov-context=test_function --cov-report=json`, JS: Jest with `collectCoverageFrom`).

## Integration with Gap Detection

When per-test data is available, `detect_gaps` can:
- Distinguish "covered by targeted test" from "incidentally covered"
- Raise findings for incidental-only coverage (gap type: Weak)
- Provide richer evidence in findings (which tests actually cover the code)
