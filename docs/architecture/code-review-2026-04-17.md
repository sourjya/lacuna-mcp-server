# Lacuna MCP Server - Architecture & Maintainability Review

> Principal-level review. 2026-04-17. Codebase: 6,332 LOC across 19 source files, 296 tests.

---

## A. Executive Summary

**Most important maintainability risks:**
1. **Three separate finding stores** (gap_detector, deep_checks, ci_auditor) with identical ID generation, creation, and clear patterns - but no shared abstraction. A change to the Finding model requires updating 3 modules.
2. **Tier threshold magic numbers** (4.0, 2.5) duplicated across 3 files with no single source of truth.
3. **Test skeleton generation** duplicated across 3 modules (suggest_mode, apply_mode, remediation_planner) with slight variations.

**Strongest reuse opportunities:**
1. Extract a `FindingStore` class that encapsulates ID generation, CRUD, and clear - used by all 3 finding producers.
2. Extract tier threshold constants and a `classify_tier()` function - used by scoring, remediation, and exporter.
3. Extract a `generate_test_code()` function - used by suggest, apply, and remediation.

**Highest duplication areas:**
1. ID generation pattern: 5 identical implementations (TG-, DC-, CI-, T-, S-) across 4 files.
2. Finding creation boilerplate: 3 near-identical `Finding(...)` construction sites.
3. Test reset fixtures: 12 test files each with a bespoke `_reset()` fixture importing different clear functions.

**Highest-confidence quick wins:**
1. Centralize tier thresholds as constants in scoring_engine.py (5 min, zero risk).
2. Add a `clear_all_state()` function and shared conftest fixture (30 min, zero risk).
3. Extract `_gen_prefixed_id(prefix, counter)` utility (15 min, zero risk).

---

## B. Findings Table

### F-01: Duplicated ID Generation Pattern
| | |
|---|---|
| **Severity** | Medium |
| **Category** | Duplicate logic |
| **Scope** | Systemic - 4 files, 5 generators |
| **Evidence** | `gap_detector._gen_finding_id`, `deep_checks._gen_dc_id`, `ci_auditor._gen_ci_id`, `test_inventory._gen_test_id`, `test_inventory._gen_source_id` |
| **Why it matters** | All 5 are identical: `global counter; fid = f"{PREFIX}-{counter:03d}"; counter += 1; return fid`. If ID format changes (e.g. to 4 digits), 5 functions need updating. |
| **Recommended refactor** | Extract to `utils/id_generator.py`: `class SequentialIdGenerator` with `__init__(prefix)` and `next() -> str` and `reset()`. Each module instantiates one. |
| **Effort** | Small (30 min) |
| **Regression risk** | None - pure internal refactor, IDs are opaque strings |
| **Payoff** | Eliminates 5x copy-paste, single place to change ID format |

### F-02: Three Separate Finding Stores
| | |
|---|---|
| **Severity** | High |
| **Category** | Missed abstraction |
| **Scope** | Systemic - 3 files |
| **Evidence** | `gap_detector._findings`, `deep_checks._deep_check_findings`, `ci_auditor._ci_findings` - each with its own dict, ID generator, add function, and clear function |
| **Why it matters** | Finding creation logic is duplicated 3 times. The `_add_ci_finding` and `_add_dc_finding` functions are near-identical to `_add_finding` but with different ID prefixes and hardcoded defaults. If Finding model changes, 3 sites need updating. state_collector must know about all 3 stores separately. |
| **Recommended refactor** | Extract `FindingStore` class in `utils/finding_store.py` with `add()`, `get()`, `list()`, `clear()`, `count`. Each module instantiates: `_store = FindingStore(prefix="TG")`. state_collector queries stores uniformly. |
| **Effort** | Medium (1-2 hours) |
| **Regression risk** | Low - internal refactor, public tool APIs unchanged |
| **Payoff** | High - eliminates 3x duplication, single Finding creation path, easier to add new finding producers |

### F-03: Tier Threshold Magic Numbers
| | |
|---|---|
| **Severity** | Medium |
| **Category** | Uncentralized constants |
| **Scope** | Repeated - 3 files, 8 occurrences |
| **Evidence** | `scoring_engine.py:200`, `remediation_planner.py:74-76`, `comprehensive_exporter.py:122` all use `>= 4.0` and `>= 2.5` inline |
| **Why it matters** | If tier thresholds change, 3 files need coordinated updates. Comments already warn about this sync requirement - a code smell indicating the constant should be extracted. |
| **Recommended refactor** | Add to `scoring_engine.py`: `TIER_NOW_THRESHOLD = 4.0`, `TIER_NEXT_THRESHOLD = 2.5`, `def classify_tier(score) -> str`. Import in remediation_planner and exporter. |
| **Effort** | Small (15 min) |
| **Regression risk** | None |
| **Payoff** | Eliminates a documented sync hazard |

### F-04: Test Skeleton Generation Duplicated 3x
| | |
|---|---|
| **Severity** | Medium |
| **Category** | Duplicate logic |
| **Scope** | Repeated - 3 files |
| **Evidence** | `suggest_mode._suggest_test_skeleton` (full language-aware), `apply_mode._apply_test_skeleton` (Python-only), `remediation_planner._generate_test_templates` (simplified) all generate `def test_{stem}_basic(): # TODO: ...` |
| **Why it matters** | Three different code paths produce test skeletons with slightly different formatting. If the template style changes, 3 files need updating. suggest_mode has the richest implementation; the others are degraded copies. |
| **Recommended refactor** | Extract `utils/test_skeleton.py` with `generate_skeleton(source_path, language, runner, gap_type, action) -> str`. All 3 modules call it. |
| **Effort** | Medium (45 min) |
| **Regression risk** | Low - output format may change slightly, but these are suggestions not contracts |
| **Payoff** | Single template source, consistent output across modes |

### F-05: Test Fixture Reset Boilerplate
| | |
|---|---|
| **Severity** | Low |
| **Category** | Test duplication |
| **Scope** | Systemic - 12 test files |
| **Evidence** | Every test file has a bespoke `@pytest.fixture(autouse=True) def _reset()` that imports and calls different combinations of clear functions. Some reset 1 module, some reset 4. |
| **Why it matters** | When a new module with state is added, every test file that touches it needs its fixture updated. The `test_execute_full_audit.py` fixture already resets 4 modules manually. This will get worse. |
| **Recommended refactor** | Add `clear_all_state()` to `state_collector.py` that calls all clear functions. Add a shared fixture in `tests/conftest.py`. Individual test files can still override if needed. |
| **Effort** | Small (30 min) |
| **Regression risk** | None - additive, existing fixtures still work |
| **Payoff** | New test files get isolation for free, no manual clear choreography |

### F-06: Deferred Import of `_findings` in 7 Modules
| | |
|---|---|
| **Severity** | Low |
| **Category** | Coupling / code smell |
| **Scope** | Systemic - 7 files, 14 import sites |
| **Evidence** | `from lacuna_mcp_server.tools.gap_detector import _findings` appears in: apply_mode (3x), remediation_planner (3x), scoring_engine (1x), suggest_mode (2x), comprehensive_exporter (2x), diff_between_runs (1x), state_collector (2x) |
| **Why it matters** | 7 modules reach into gap_detector's private state. This is the highest-coupled variable in the codebase. If _findings moves or changes type, 14 import sites break. The deferred imports are necessary to avoid circular deps, but the coupling is a design smell. |
| **Recommended refactor** | If F-02 (FindingStore) is implemented, modules would import the store instance instead of a raw dict. Alternatively, add accessor functions to gap_detector (`get_all_findings() -> dict`) to decouple from the internal representation. |
| **Effort** | Medium (1 hour, coupled with F-02) |
| **Regression risk** | Low |
| **Payoff** | Reduces coupling from 14 private-variable imports to function calls or store references |

### F-07: `_analyze_flakiness` Recompiles Regex on Every Call
| | |
|---|---|
| **Severity** | Low |
| **Category** | Performance |
| **Scope** | Local - 1 file |
| **Evidence** | `deep_checks.py:221` - `flaky_patterns = re.compile(...)` inside the function body, while the other 3 patterns (`_HIGH_VALUE_PATTERNS`, `_PARSER_PATTERNS`, `_PERF_PATTERNS`) are correctly compiled at module level |
| **Why it matters** | Inconsistency. The other patterns are module-level constants; this one is recompiled per call. Not a performance issue at current scale, but breaks the established pattern. |
| **Recommended refactor** | Move to module level: `_FLAKY_PATTERNS = re.compile(...)` |
| **Effort** | Trivial (2 min) |
| **Regression risk** | None |
| **Payoff** | Consistency with sibling patterns |

### F-08: `generate_tool_documentation()` is Never Called
| | |
|---|---|
| **Severity** | Low |
| **Category** | Dead code |
| **Scope** | Local - 1 file |
| **Evidence** | `instruction_validator.py:72` defines `generate_tool_documentation()`. It's tested but never called by any production code. `_validate_server()` in server.py only calls `validate_instructions_against_tools()`. |
| **Why it matters** | Dead code adds maintenance surface. It's tested (3 tests), so it's not free to carry. |
| **Recommended refactor** | Keep it - it's a useful developer utility for bootstrapping SERVER_INSTRUCTIONS. Document it as a dev-only helper. Not worth removing. |
| **Effort** | None |
| **Regression risk** | N/A |
| **Payoff** | N/A - explicitly calling this out as acceptable |

### F-09: `FileCoverage` is a Dataclass in a Tools Module
| | |
|---|---|
| **Severity** | Low |
| **Category** | Misplaced responsibility |
| **Scope** | Local - 1 file |
| **Evidence** | `coverage_analyzer.py` defines `FileCoverage` as a `@dataclass`. All other data structures live in `models/`. |
| **Why it matters** | Breaks the convention that all data models live in `models/`. A developer looking for data structures won't find this one. |
| **Recommended refactor** | Move `FileCoverage` to `models/coverage_models.py` (or add to `models/inventory_models.py`). |
| **Effort** | Small (15 min) |
| **Regression risk** | None - import path changes only |
| **Payoff** | Consistency with project structure convention |

### F-10: `conftest.py` is Empty
| | |
|---|---|
| **Severity** | Low |
| **Category** | Missed reuse |
| **Scope** | Systemic - affects all 12+ test files |
| **Evidence** | `tests/conftest.py` contains only a docstring. No shared fixtures despite every test file needing state reset. |
| **Why it matters** | See F-05. The conftest is the natural home for shared test infrastructure. |
| **Recommended refactor** | Coupled with F-05 - add `clear_all_state` fixture here. |
| **Effort** | See F-05 |
| **Regression risk** | None |
| **Payoff** | See F-05 |

---

## C. Refactor Roadmap

### Phase 1: Safe Quick Wins (< 1 hour total, zero regression risk)

| Item | Finding | Time |
|------|---------|------|
| Centralize tier thresholds | F-03 | 15 min |
| Move flaky regex to module level | F-07 | 2 min |
| Move FileCoverage to models/ | F-09 | 15 min |
| Add clear_all_state + conftest fixture | F-05, F-10 | 30 min |

**Why Phase 1:** These are mechanical changes with no behavioral impact. Each can be done in a single commit. No dependencies between them.

**Test after:** `uv run pytest -v` - all 296 tests should pass unchanged.

### Phase 2: Moderate Refactors (2-3 hours total, low regression risk)

| Item | Finding | Time | Depends on |
|------|---------|------|-----------|
| Extract SequentialIdGenerator | F-01 | 30 min | None |
| Extract test skeleton generator | F-04 | 45 min | None |
| Extract FindingStore | F-02 | 1.5 hours | F-01 |
| Replace _findings imports with accessors | F-06 | 30 min | F-02 |

**Why Phase 2:** These introduce new abstractions. F-02 is the highest-value refactor in the codebase but touches 3 modules and their tests. F-01 should be done first since FindingStore will use it.

**Implementation order:** F-01 -> F-02 -> F-06 -> F-04 (independent)

**Test after:** Full test suite + verify export JSON format unchanged.

### Phase 3: Structural Improvements (future, when needed)

| Item | Description | Trigger |
|------|-------------|---------|
| Formalize module state as classes | Replace module-level dicts with stateful service objects | When adding multi-session support |
| Add a response formatter abstraction | Standardize the `lines = [...]; "\n".join(lines)` pattern | When adding output format options (HTML, JSON responses) |
| Extract CI config parser | Replace keyword-in-string with proper YAML parsing | When CI audit accuracy matters |

**Why Phase 3:** These are architectural changes that aren't justified by current duplication levels. They become valuable when specific features are added.

---

## D. Patch Proposals (Top 5)

### Patch 1: Tier Threshold Constants (F-03)

In `scoring_engine.py`, add after `DEFAULT_WEIGHTS`:
```python
TIER_NOW_THRESHOLD = 4.0
TIER_NEXT_THRESHOLD = 2.5

def classify_tier(score: float) -> str:
    if score >= TIER_NOW_THRESHOLD:
        return "NOW"
    if score >= TIER_NEXT_THRESHOLD:
        return "NEXT"
    return "LATER"
```

Then replace all inline `>= 4.0` / `>= 2.5` checks in `remediation_planner.py` and `comprehensive_exporter.py` with imports of these constants or calls to `classify_tier()`.

### Patch 2: SequentialIdGenerator (F-01)

Create `utils/id_generator.py`:
```python
class SequentialIdGenerator:
    def __init__(self, prefix: str) -> None:
        self._prefix = prefix
        self._counter = 1

    def next(self) -> str:
        fid = f"{self._prefix}-{self._counter:03d}"
        self._counter += 1
        return fid

    def reset(self) -> None:
        self._counter = 1
```

Replace in each module: `_id_gen = SequentialIdGenerator("TG")` and `fid = _id_gen.next()`.

### Patch 3: Flaky Regex to Module Level (F-07)

In `deep_checks.py`, move from inside `_analyze_flakiness()` to module level alongside the other 3 patterns:
```python
_FLAKY_PATTERNS = re.compile(
    r"(retry|flaky|intermittent|timeout|sleep|wait|poll|eventual)", re.IGNORECASE
)
```

### Patch 4: Shared Test Fixture (F-05)

In `tests/conftest.py`:
```python
import pytest

@pytest.fixture(autouse=True)
def _reset_all_state():
    """Reset all module-level state before and after each test."""
    _do_reset()
    yield
    _do_reset()

def _do_reset():
    from lacuna_mcp_server.tools.project_context import _clear_project_context
    from lacuna_mcp_server.tools.test_inventory import _clear_inventory
    from lacuna_mcp_server.tools.coverage_analyzer import _clear_coverage_data
    from lacuna_mcp_server.tools.gap_detector import _clear_findings
    from lacuna_mcp_server.tools.deep_checks import _clear_deep_checks
    from lacuna_mcp_server.tools.ci_auditor import _clear_ci_findings
    from lacuna_mcp_server.tools.remediation_planner import _clear_remediation
    from lacuna_mcp_server.tools.diff_between_runs import _clear_previous_findings
    from lacuna_mcp_server.tools.scoring_engine import _reset_weights
    from lacuna_mcp_server.tools.step_orchestrator import _reset_orchestrator

    _clear_project_context()
    _clear_inventory()
    _clear_coverage_data()
    _clear_findings()
    _clear_deep_checks()
    _clear_ci_findings()
    _clear_remediation()
    _clear_previous_findings()
    _reset_weights()
    _reset_orchestrator()
```

Then remove individual `_reset` fixtures from test files (they become redundant).

### Patch 5: FileCoverage to Models (F-09)

Move `FileCoverage` dataclass from `coverage_analyzer.py` to `models/coverage_models.py`. Update the single import in `coverage_analyzer.py`. Update the test import in `test_coverage_analyzer.py`.

---

## E. Consolidation Themes

### Theme 1: Finding Store Unification
**Findings:** F-01, F-02, F-06
**Workstream:** Extract `FindingStore` + `SequentialIdGenerator`, replace 3 separate stores, replace 14 private-variable imports.
**Impact:** Touches gap_detector, deep_checks, ci_auditor, state_collector, and all downstream consumers.

### Theme 2: Constant Centralization
**Findings:** F-03, F-07
**Workstream:** Centralize tier thresholds, move regex to module level.
**Impact:** Minimal - scoring_engine, remediation_planner, exporter, deep_checks.

### Theme 3: Test Infrastructure
**Findings:** F-05, F-10
**Workstream:** Shared conftest fixture, clear_all_state function.
**Impact:** All 12+ test files benefit, new test files get isolation for free.

### Theme 4: Code Generation Consolidation
**Findings:** F-04
**Workstream:** Extract shared test skeleton generator.
**Impact:** suggest_mode, apply_mode, remediation_planner.

### Theme 5: Model Placement Consistency
**Findings:** F-09
**Workstream:** Move FileCoverage to models/.
**Impact:** Single file move, 2 import updates.

---

## F. Do Not Miss List

| Area | Reviewed | Finding |
|------|----------|---------|
| Constants and magic values | Yes | F-03 (tier thresholds). Scoring weights are already named constants. |
| DTO and schema duplication | Yes | No duplication - models are well-separated. F-09 is a placement issue only. |
| Auth and permission checks | Yes | Apply mode gate (`_check_apply_mode`) is correctly centralized in one function. |
| Logging and exception handling | Yes | Loguru configured once in server.py. Tools return error strings, never raise. Consistent. |
| API response consistency | Yes | All tools return markdown strings. Consistent pattern. |
| Database access patterns | N/A | No database - in-memory state only. |
| Validation paths | Yes | Enum validation via Pydantic. `validate_project_context_completeness` is the only custom validator. No duplication. |
| Frontend form/state duplication | N/A | No frontend. |
| Test utilities and fixtures | Yes | F-05, F-10. Major opportunity. |
| Config and environment access | Yes | Single `os.getenv("FASTMCP_LOG_LEVEL")` in server.py. Clean. |
| Dependency duplication | Yes | Clean - 3 runtime deps (mcp, pydantic, loguru), 2 dev deps (pytest, ruff). No overlap. |
| Dead code and unused abstractions | Yes | F-08 (`generate_tool_documentation`) - intentionally kept as dev utility. No other dead code found. |
| Circular dependency management | Yes | Deferred imports used consistently. No actual circular deps at runtime. F-06 notes the coupling cost. |
| Public contract drift | Yes | SERVER_INSTRUCTIONS validated at startup against tool registry. 58/58 match confirmed. No drift. |
| State management consistency | Yes | All modules use the same pattern (module-level dict + clear function). Consistent but duplicated (F-02). |
