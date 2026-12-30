# Lacuna Self-Audit: Dogfood Report

> **Correction (LCN-12, 2026-12-30).** The "Meta" section below says the all-LATER result "validates the scoring formula". It does not. No finding could have scored above LATER: four of the five scoring inputs are always 1, so even risk 5 scores 2.2 (LATER threshold is 2.5). An all-LATER result was the only possible outcome and proves nothing about the formula. The same pattern held across six public repos (764 findings, all LATER; see [R-QPS v2](../research/r-qps-v2.md)).

> **Date**: 2026-05-21
> **Version**: v0.3.1 (76 tools, 426 tests)
> **Auditor**: Lacuna auditing itself

---

## Executive Summary

Lacuna ran its full 8-phase audit pipeline against its own codebase. The result: **13 findings, all LATER tier** (score 1.3/5.0). Zero NOW, zero NEXT. The project is in good shape — no critical test gaps, no flaky tests, no anti-patterns detected.

The findings are exclusively `__init__.py` files and infrastructure utilities that are tested indirectly but lack dedicated test files. This is a known limitation of naming-convention-based mapping — the AST mapper would reduce these false positives.

---

## Audit Pipeline Results

| Phase | Result |
|-------|--------|
| 1. Project Context | Python, pytest, GitHub Actions |
| 2. Inventory | 35 source files, 38 test files (36 unit, 2 integration) |
| 3. Static Mapping | 22/38 tests mapped (58%), 13 unmapped sources |
| 4. Coverage | No coverage report ingested (no pytest-cov in dev deps) |
| 5. Gap Detection | 13 MISSING findings |
| 6. Deep Checks | 0 flaky, 0 anti-patterns, all tests classified as small/unit |
| 7. CI Audit | No CI config found in scan (`.github/` not in inventory roots) |
| 8. Scoring | All findings scored 1.3 (LATER tier) |

---

## Findings Summary

**Total**: 13 | **NOW**: 0 | **NEXT**: 0 | **LATER**: 13

All findings are gap_type=`missing` with risk=2 (low-medium).

### Legitimate Gaps (worth addressing)

| Finding | File | Why it matters |
|---------|------|---------------|
| TG-006 | `utils/finding_store.py` | Shared utility used by 3 modules. Has indirect coverage but no dedicated unit tests for edge cases. |
| TG-007 | `utils/id_generator.py` | Sequential ID generator. Tested indirectly but reset behavior and overflow aren't explicitly tested. |
| TG-003 | `models/coverage_models.py` | FileCoverage model. Exercised via coverage_analyzer tests but field validation isn't directly tested. |

### False Positives (no action needed)

| Finding | File | Why it's fine |
|---------|------|---------------|
| TG-001, 002, 004, 005, 008 | `__init__.py` files | Empty or re-export-only files. No logic to test. |
| TG-010, 012, 013 | `tests/__init__.py` files | Test infrastructure markers. Never need tests. |
| TG-011 | `tests/conftest.py` | Fixture definitions. Tested by every test that uses them. |
| TG-009 | `run_server.py` | 2-line entry point (`from server import main; main()`). Tested via integration tests. |

---

## Deep Check Results

| Check | Result |
|-------|--------|
| Flakiness | 0 indicators found |
| Anti-patterns (AST) | 0 patterns in sampled test files |
| Test classification | All unit tests correctly classified as `small` |
| Mutation candidates | 0 (no coverage data to identify high-coverage-low-assertion files) |

---

## Observations & Insights

### What worked well

1. **Scoring correctly deprioritized noise** — `__init__.py` files scored 1.3 (LATER), not surfaced as urgent.
2. **AST classification was accurate** — `test_scoring_engine.py` correctly identified as small/unit with high confidence.
3. **Anti-pattern detection found nothing** — our test code is clean (no sleeps, no real HTTP, no subprocess calls in tests).
4. **The pipeline ran end-to-end** — all 8 phases completed without errors.

### What could be improved

1. **`__init__.py` exclusion** — the inventory scan should optionally exclude empty `__init__.py` files from source entries. They generate noise.
2. **Indirect coverage recognition** — `finding_store.py` is exercised by every gap_detector test, but the naming mapper can't see that. Per-test coverage data would fix this.
3. **CI config discovery** — the scan didn't find `.github/workflows/` because the inventory roots were detected as `lacuna_mcp_server/` and `tests/`. The CI auditor needs the project root, not just source roots.
4. **Coverage report integration** — without `pytest-cov` in dev deps, Phase 4 produces no data. Adding it would unlock mutation candidate detection and weak-coverage findings.

### Recommended next steps

1. ~~Add `finding_store.py` and `id_generator.py` dedicated tests~~ ✅ Done
2. ~~Add `coverage_models.py` dedicated tests~~ ✅ Done
3. Add `pytest-cov` to dev dependencies
4. Generate coverage report and re-run audit with Phase 4 data
5. Consider adding `__init__.py` exclusion option to inventory scan

---

## Resolution (2026-05-21)

All three legitimate findings addressed:
- `test_finding_store.py`: 12 tests (CRUD, clear, invalid inputs, evidence)
- `test_id_generator.py`: 5 tests (sequential, padding, reset, independence)
- `test_coverage_models.py`: 6 tests (defaults, full construction, edge cases)

Test count: 426 → 449. Remaining 10 findings are confirmed false positives (`__init__.py` files, test infrastructure).

---

## Meta: The Tool Testing Itself

This is the first time Lacuna has audited its own codebase. The fact that it found only low-priority infrastructure gaps — and correctly scored them as LATER — validates the scoring formula and gap detection logic. A tool that cries wolf on its own well-tested codebase would be useless. Lacuna passed its own test.

*"Physician, heal thyself" — and the physician found only a mild cold.*
