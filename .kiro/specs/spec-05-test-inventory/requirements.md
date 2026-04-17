# spec-05-test-inventory: Requirements

## User Stories

1. **US-01**: As a developer, I can run an inventory scan to discover all source files, test files, fixtures, CI configs, and coverage artifacts so that the audit has a complete picture of the codebase.
   - AC: `run_inventory_scan` discovers files matching known patterns
   - AC: Classifies test files by level (unit/integration/e2e) using directory naming conventions
   - AC: Classifies test files by size (small/medium/large) using heuristics
   - AC: Discovers CI config files, coverage artifacts, benchmark files, fuzz targets
   - AC: Respects paths_included/paths_excluded from project context
   - AC: Respects .gitignore patterns

2. **US-02**: As a developer, I can manually add or correct test and source entries so that the inventory is accurate when auto-detection misses something.
   - AC: `add_test_entry` accepts file path, test name, level, size, framework
   - AC: `add_source_entry` accepts file path, language, line count
   - AC: Both generate stable IDs

3. **US-03**: As a developer, I can list and filter inventory entries so that I can review what was found.
   - AC: `list_test_entries` supports filtering by level and size
   - AC: `list_source_entries` supports filtering by language
   - AC: Both return markdown-formatted output

4. **US-04**: As a developer, I can get an inventory summary so that I see aggregate stats at a glance.
   - AC: `get_inventory_summary` returns source/test roots, file counts, breakdowns by level/size
   - AC: Summary includes coverage artifacts and CI files found

5. **US-05**: As a developer, I can clear the inventory to start over.
   - AC: `clear_inventory` resets all entries and summary

## Non-Functional Requirements

- NFR-01: Inventory scan completes in < 5 seconds for repos up to 10K files
- NFR-02: Scan respects .gitignore via pathspec or similar
- NFR-03: All entries have stable IDs for cross-referencing in later phases

## Out of Scope

- Parsing file contents (that's the LLM's job via client file tools)
- Coverage report ingestion (spec-06)
- Test-to-source mapping (spec-06)
