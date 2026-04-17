# spec-06-coverage-analyzer: Design

## Architecture

```
lacuna_mcp_server/
└── tools/
    └── coverage_analyzer.py    # Parsers + 6 MCP tools
```

No new models file - coverage data is stored as simple dicts in module state.

## Data Structures

```python
@dataclass
class FileCoverage:
    file_path: str
    line_rate: float        # 0.0-1.0
    branch_rate: float      # 0.0-1.0, -1.0 if not available
    lines_covered: int
    lines_total: int
    branches_covered: int
    branches_total: int

# Module state
_file_coverages: dict[str, FileCoverage] = {}   # keyed by file_path
_test_to_source_map: dict[str, list[str]] = {}  # test_path -> [source_paths]
_source_to_test_map: dict[str, list[str]] = {}  # source_path -> [test_paths]
```

## Format Detection

Auto-detect from content:
- Starts with `<` or `<?xml` -> try Cobertura XML
- Starts with `TN:` or `SF:` -> LCOV

## Cobertura XML Parser

Standard Cobertura XML structure:
```xml
<coverage line-rate="0.85" branch-rate="0.70">
  <packages>
    <package>
      <classes>
        <class filename="src/app.py" line-rate="0.90" branch-rate="0.80">
          <lines>
            <line number="1" hits="1"/>
          </lines>
        </class>
      </classes>
    </package>
  </packages>
</coverage>
```

## LCOV Parser

Standard LCOV format:
```
TN:test_name
SF:/path/to/file.py
DA:1,1
DA:2,0
DA:3,1
LF:3
LH:2
end_of_record
```

## Static Test-to-Code Mapping

Naming convention heuristics:
- `test_foo.py` -> `foo.py` (Python)
- `foo.test.ts` -> `foo.ts` (JS/TS)
- `foo_test.go` -> `foo.go` (Go)

Search inventory source entries for matches.

## Tools

| Tool | Args | Returns |
|------|------|---------|
| `ingest_coverage_report` | `file_path: str` | Summary of ingested data |
| `build_static_test_map` | None | Mapping summary + unmapped files |
| `get_coverage_summary` | None | Per-file coverage markdown |
| `list_uncovered_files` | `threshold: float = 0.5` | Files below threshold |
| `list_weakly_covered_files` | `line_threshold: float = 0.8, branch_threshold: float = 0.5` | High line, low branch |
| `clear_coverage_data` | None | Confirmation |
