# Changelog

## Unreleased

### Impact rating phase 2: reach, entry files inherit from imports (LCN-20)

- **Reach** (`impact/rate.py`, spec 4.4): an entry file (`entry-class` or `entry-function` match) takes the highest own level among the files it imports, minus 1. One hop only; caps still apply. Import graph: an `imports` fact equals a module name of a file (path as dots, leading parts stripped, one-part names unused) or one plus one more name; longest name, then first path, wins. Reason shown: `reach:<line> imports <path> (level N)`.
- **Gate A5, run 2026-12-31** (level 4-5, medians over 7 usable repos): reach off catch 0.3241, lift 1.1598, share 0.1218; reach on catch 0.4545, lift 1.1302, share 0.1680. Catch +13.0 points (need 10), lift 1.13 (need 1.0), share 16.8% (limit 35%). **Passes: `REACH_ENABLED = True`.** Level 5 unchanged (reach tops out at 4). A1, A4, A8 pass in all 9 repos; A2 and A3 hold against the old baseline.
- **Baseline** `tests/benchmark/baseline.json` rewritten with reach on. `scripts/run_benchmark.sh` now records the real `REACH_ENABLED` in the baseline instead of a fixed `false`.
- Tests: `test_impact_rate.py` +6 (T-14, T-15, non-entry, one hop, stripped module name, cap over reach); `test_reach_is_off` became `test_reach_is_on`; `test_run_benchmark.py` checks the baseline's `reach_enabled` matches the constant.
### Impact rating phase 3: review screen and impact file (LCN-21, spec 4.5)

- **Impact file** (`impact/store.py`): schema 2.0 `entries` (`path`, `level`, `source`, `answer`, `reason`, `cites`, `blob`) are read and written here; `rate.py` now asks `store.winning_entry`. Exact file beats `/**`, longest `/**` wins, confirmed beats model; model entries only raise and need the current blob. Written sorted by path, 2-space indent, newline at end. The first 2.0 write keeps a legacy 1.0 file's confirmed areas; the legacy `impact init` writer refuses to overwrite a 2.0 file, and the legacy reader treats it as absent.
- **`lacuna impact review [DIR]`** (`impact/review.py`): one row per area with a file at 4 or 5 or a model entry; Enter writes nothing, `s` rates the area (one `/**` entry, or one per file for `<dir>/*` and `.`), `o` goes file by file. Answers to the Friday night question are picked by a word, never a number. Lowering a rules-level-5 file needs a 10+ character reason. Two open questions, then the one-third check. Exits 2 without a terminal.
- **MCP tools** (core profile, now 9 tools): `impact_review` returns the rows as JSON; `impact_record_answer` takes `path`, `answer` (1 to 5 or `not_sure`), `reason` and `quote`, and refuses an empty `quote` (R-15). `impact_questions` / `record_impact_answer` stay until phase 4 (LCN-25).
- Tests: `test_impact_store.py` (12: T-26, T-27, T-28), `test_impact_review.py` (18: T-24, T-25, T-29, T-35). Gate A6 (a first-time user under 5 minutes) is not run yet.

### Impact rating phase 1: AST file rating with 12 built-in rules (LCN-19, ADR-002)

- **Facts** (`lacuna_mcp_server/impact/facts.py`, spec 4.3): 10 kinds read with `ast` (imports with relative imports resolved, calls, assigns, functions, classes, bases, decorators, stored fields, decimal fields, path parts), each with its line. File names are never facts.
- **Rules** (`impact/rules.py`, `rules/impact_rules.json`): the 12 built-in rules as data. Match modes exact, prefix (imports end at a dot: `stripes` is not `stripe`), suffix, word; no regex. Strict validation: a bad key or value in a built-in or `.lacuna/learned-rules.json` rule exits 2 naming the rule id and key.
- **Rating** (`impact/rate.py`): own level from raise rules (else 2), cap rules lower it, a schema 2.0 `.lacuna/impact.json` entry wins (model entries only raise and need the current blob). `REACH_ENABLED = False` until phase 2. Unparseable files stay at 2, "could not parse".
- **`lacuna impact draft [DIR] [--json]`** now rates every source file with this pipeline and writes nothing: the "not read" line, files per level, the 20 highest files with reasons. The legacy Python API `draft.run_impact_draft` (schema 1.0 area file) stays for `impact init` and upkeep until phase 3.
- **Findings** carry `impact` (the file's level) and `impact_source` (`rules`, `model`, `confirmed`); `schema_version` stays 1.0. A confirmed area in a legacy 1.0 impact file still wins. Open: spec 4.5 says a finding outside any source file is impact 3; it stays 2, because 3 moves such findings from LATER to NEXT (pinned by `test_cli_ergonomics.py`).
- **`lacuna impact score`** adds `level5`, `level45` and per-rule `rules` sets (rate, lift, catch, share).
- **Benchmark** (`scripts/run_benchmark.sh` now checks A1, A4, A8; `WRITE_BASELINE=1` writes `tests/benchmark/baseline.json`). Run 2026-12-31: A1, A4, A8 pass in all 9 repos (level 5 share 0.6% to 8.8%). Usable repos 7. Medians: level 5 lift 1.3094, catch 0.125, share 0.0293; level 4-5 lift 1.1598, catch 0.3241, share 0.1218. S1: continue. Level 5 lift below 1.0 in pretix (0.84), saleor (0.74), wagtail (0.0, 4 files).
- Tests: `test_impact_facts.py` (18), `test_impact_rules.py` (20), `test_impact_rate.py` (24), +1 in `test_impact_history.py`, +3 in `tests/integration/test_run_benchmark.py`.

### Impact rating phase 0: history scorer and benchmark harness (LCN-18, ADR-002)

- **Source file set, "not read" line, areas** (`lacuna_mcp_server/impact/files.py`, spec 4.2): `git ls-files` (or every file outside git), `.py` only, test/doc/vendored folders and test file names dropped, generated files counted and skipped. The line reads e.g. `Rated 3 of 3 Python files. Generated, skipped: 1. Not read: 2 .ts, 1 .js.` Areas split at 4% of all lines up to 30; a folder with no child folder is never split, so a one-file repo is the single area `.`.
- **`lacuna impact score [DIR] [--json]`** (`lacuna_mcp_server/impact/history.py`, spec 4.6): touches and fixes per file over 5 years of non-merge commits, `rate`/`lift`/`catch`/`share` for any file set, `not enough history` (exit 0, JSON `{"usable": false}`) under 15 fixes. Writes nothing.
- **Benchmark**: `scripts/run_benchmark.sh` clones the 9 repos pinned in `tests/benchmark/repos.json` (blobless) and scores each. First run, 2026-12-31: 9 of 9 scored, 7 usable (django-oscar and healthchecks have under 15 fixes); 4,699 source files, 50,063 touches, 561 fixes, overall rate 0.0112.
- **Decision and spec**: ADR-002 (rate files, rules are data, no database in the scan, confirmed labels); spec copied to `.kiro/specs/spec-26-impact-rating-learning-loop/`.
- Tests: `tests/unit/test_impact_files.py` (9), `tests/unit/test_impact_history.py` (15), `tests/integration/test_run_benchmark.py` (2).

### `lacuna pseudo-test` (LCN-14, ADR-001 step 8b)

- **New opt-in command**: empties each covered function (changed since `HEAD~1` by default, or `--all`), runs only its covering tests (from coverage.py per-test contexts) with a timeout, restores it, and reports `lacuna-pseudo-tested` when no test fails. `--dry-run` lists functions and tests without editing (`lacuna_mcp_server/pseudo_test.py`).
- **Safe restore**: refuses a dirty tree; backs each file up to `.lacuna/pseudo-test-backup/`, restores on any exit including SIGTERM and Ctrl-C (exit 130), checks the SHA-256 afterwards, and restores leftovers from a killed run first.
- **Registry**: `pseudo-tested` renamed `lacuna-pseudo-tested`, status `planned` -> new status `command` (rendered on `pillars.md`). Docs: `scan-cli.md`, `rules.md`.
- Tests: `tests/unit/test_pseudo_test.py` (12).

### CLI ergonomics (LCN-13)

- **`--rule IDS` / `--severity TIERS`** on `lacuna scan`: comma lists that narrow the printed output and the new-blocking gate. Findings files and the stale-baseline check stay unfiltered.
- **`--format sarif`**: SARIF 2.1.0 with the lacuna fingerprint in `partialFingerprints["lacuna/v1"]` (`lacuna_mcp_server/sarif.py`).
- **`lacuna explain RULE_ID`**: the `explain_rule` MCP tool's text from `rules/registry.json`; unknown rule exits `2`.
- **`.lacuna/config.toml`** `[scan]` defaults for `format`, `max_hints`, `rule`, `severity`, `baseline` (stdlib `tomllib`); flags win, unknown keys exit `2`.
- **`lacuna diff REF`**: shorthand for `scan --changed REF`. Hint rule IDs are coloured on a TTY unless `NO_COLOR` is set.
- **`lacuna watch`**: re-scan on change by polling (`--interval`, default 1s), no new dependency (`lacuna_mcp_server/watch.py`).
- Tests: `tests/unit/test_cli_ergonomics.py` (19). Docs: `docs/guide/scan-cli.md`.

### v1 weighted scorer removed (LCN-15)

- **Breaking: six MCP tools removed** from the `full` profile (79 -> 73 tools): `score_all_findings`, `get_scoring_weights`, `set_scoring_weights`, `add_modifier_to_finding`, `remove_modifier_from_finding`, `list_priority_modifiers`. `tools/scoring_engine.py` is deleted.
- **Breaking: `priority_score` and `modifiers_applied` removed** from findings. Old JSON files that carry them still load (extra keys are ignored).
- **v2 tier everywhere**: `execute_full_audit` phase 8 now ranks every store with impact x likelihood (`## Phase 8: Ranking`). The remediation plan, test templates, PR checklist and `export_audit_report` sort by tier then exposure (`ranking.rank_key`) and add a CHECK group; the export's plan entries carry `exposure`, not `score`. The core `summary` no longer guesses a tier for unranked findings; it counts them as `unranked`. `compare_runs` shows each persisting finding's tier and any tier move.
- Docs: rules, methodology, MCP tools, README and ADR-001 describe the v2 ranking only.

### Impact file housekeeping (LCN-16)

- **`.gitignore`**: `.lacuna/impact.json` and `.lacuna/baseline.json` are no longer ignored, so teams can commit them. `findings.json`, `index.json` and `runs/` stay ignored. Covered by `tests/unit/test_gitignore.py`.
- **Tie-break question (LCN-17)**: when every area ends `lacuna impact init` at level 5, it asks "If everything crashed at once, which area would you fix first?". The pick stays at 5 and the rest drop to 4, each with a reason naming the pick. A blank reply or "Not sure" keeps all at 5. Only a person may answer. Terminal flow only; the MCP tools do not offer it yet.

### R-QPS v2, steps 3-6 (LCN-10)

- **`lacuna impact draft` (3)**: proposes an impact level (1-5) per area from imports, calls and class names and writes `.lacuna/impact.json` (own `schema_version: "1.0"`). Re-drafting keeps confirmed areas and is byte-identical on one commit; the longer path wins.
- **New ranking (4)**: every finding from every store (gap, CI, local gate) gets `impact`, `likelihood`, `exposure` (impact x likelihood), `tier` (NOW, NEXT, LATER, CHECK), `impact_assumed` and `rank_notes`. Likelihood uses commit and branch-count bands measured from the HEAD commit date, +1 for changed-untested lines. Hints and the core `summary` order by tier. Closes LCN-9 item 13. The v1 weighted scorer still exists; its removal is separate.
- **`lacuna impact init` (5)**: up to six area questions ("If this broke on a Friday night...") and two open ones, in the terminal or through the new core tools `impact_questions` and `record_impact_answer`. Agents are refused as answerers, "Not sure" keeps the draft, lowering a drafted level-5 area needs a reason.
- **Upkeep (6)**: with an impact file, `lacuna scan` prints new areas drafted at 4-5 and impact paths that match no file on stderr.
- **ADR-001** is Accepted (decision 3 approved by the owner).

### R-QPS v2, steps 7-8 (LCN-10)

- **Suite lines (7)**: `lacuna scan` prints one `quadrant:` line (which kinds of testing exist: Q1 unit/integration, Q2 end-to-end, Q4 performance and fuzz/property; Q3 cannot be seen) and one `pyramid:` line (test files per level, `top-heavy` flag) on stderr.
- **`lacuna-changed-untested` (8)**: with `--changed REF`, changed lines the coverage report shows no test ran become a finding at the first such line. Coverage readers now keep missed line numbers (Cobertura, LCOV `DA:`, coverage.py `missing_lines`). Registry rule renamed from `changed-untested` to the `lacuna-` prefix.
- **`pseudo-tested`** is not built yet.

### R-QPS v2, steps 1-2 (LCN-10)

- **ADR-001** records the v2 model: Trust as a fifth pillar, impact x likelihood ranking with no compatibility mode (both accepted), and drafted impact with guided questions (awaits the owner's OK).
- **Breaking: findings schema 2.0.** Each finding has a `pillars` list (R, Q, P, S, T) copied from its rule in `rules/registry.json`. The v1 `rqps` object (always-empty Quadrant, Pyramid and Size) is removed. `findings.json`, `baseline.json`, `index.json` and `config.json` now write `schema_version: "2.0"`.
- **Kiro Rails**: `/review-test-quality` gains a line about `pillars`, as a patch in `docs/fleet-updates/kiro-rails-review-test-quality-schema-2.patch`. The save hook reads hint text, not JSON, so it needs no change.

### Scan improvements (LCN-9, items 8-12, 14-16)

- **Coverage (8, 9)**: `lacuna scan` reads `coverage.xml`, `coverage/cobertura-coverage.xml`, `lcov.info`, `coverage/lcov.info` or `coverage.json`, matches report paths to repo files (Cobertura `<source>` roots, then longest unique path ending) and prints a one-line status on stderr naming unmatched files or saying none was found. Covered files no longer get "no test"; low-coverage and weak-branch rules now run in the scan. Reports without branch data no longer flag every file as weak-branches.
- **No-test noise (10)**: `lacuna-unmapped-source` skips tests, docs and examples folders, `conftest.py` and Python files with no executable statements.
- **Test detection (11)**: a test-named file is a test only in a test folder or when it defines a test (per language, at line start), so `tools/test_inventory.py` is source again.
- **Test-code checks (12)**: Python `ast` checks for no assertion, fixed sleep and live HTTP run in the scan with the Semgrep rule IDs. The Kiro Rails hook fix (print a line on exit 2) is a patch in `docs/fleet-updates/kiro-rails-test-quality-hint-exit2.patch` (KRL-113).
- **CI checks (14)**: only CI files that run a test command are checked; `lacuna-ci-fail-fast` is removed (GitHub defaults fail-fast to true).
- **Agent findings (15)**: the `add_finding` MCP tool stores `source: model`.
- **Docs (16)**: `redundant` and `slow` are marked planned.

### Research and guide corrections (LCN-12)

- **Coverage contexts**: research docs say `--cov-context=test` for pytest-cov; `test_function` only as coverage.py's `dynamic_context` setting.
- **mutmut**: targeted mutation guidance no longer prints the removed `--paths-to-mutate`; it says to set `source_paths` in the `[mutmut]` section of `setup.cfg` (checked against mutmut 3.10).
- **Claims**: the 5x defect figure is against unchanged code; the 2014 coverage study now cites Chen et al. (ASE 2020); the dogfood report has a correction note (all-LATER was the only possible result).
- **Archived drafts**: the two research drafts with dead citation markers are marked archived.
- **`.gitignore`**: `scan-cli.md` now says `.lacuna/*` plus `!.lacuna/baseline.json`, since a `!` line inside an ignored folder has no effect.
- **Behaviour tests** for `_finding_path`, `_enclosing_function`, `_detect_weak_branch_coverage`, `_list_ci_findings`, `_get_ci_summary` and `_module_for`: emptying any of them now fails a test.

### Rule registry as single source (LCN-11)

- **Registry**: `lacuna_mcp_server/rules/registry.json` lists every rule (live and planned) with its R-QPS/Trust pillars, state, question and how it helps. LG-01/LG-02 are non-blocking there, matching v1.0.1.
- **`explain_rule`** reads detector why/fix text from the registry; the `_DETECTOR_RULES` copy in `core_tools.py` is gone. A planned check now answers "planned, not built yet" instead of "unknown rule".
- **Generated pages**: `scripts/render_pillars.py` writes `docs/guide/pillars.md` and the Kiro Rails rule map in `docs/guide/kiro-rails-integration.md` (from each LG rule's `prevented_by`). `--check` fails when either is stale; `tests/unit/test_rule_registry.py` runs it and checks registry against code.
- **Links**: the pillars page is linked from the README docs table and the guide index.

### Docs: rule registry and corrections (LCN-11, LCN-12)

- **Rule registry**: `docs/guide/rules.md` now lists every rule ID in the code (4 coverage, 5 deep-check, 5 hosted CI, LG-01 to LG-06, 12 Semgrep) with gap type, risk, fix, files checked and blocking. States that no rule blocks in v1.0.1 and that only the Risk part of R-QPS is filled in today.
- **Corrections**: README no longer says every finding has full R-QPS tags; methodology and the guide index no longer say LG-01/LG-02 block; code comments in `local_gate_auditor.py` and `remediation_planner.py` (NOW threshold is 3.5, not 4.0) match the code.
- **Docs check**: `tests/unit/test_docs_consistency.py` fails on broken links or stale versions (0.3.1, 1.0.0) in README.md and `docs/guide/`, on a rule missing from `rules.md`, on a wrong LG blocking cell, or on drifted tier thresholds.

### Gate Fixes (v1.0.1)

- **Install**: `mcp[cli]` pinned to `>=1.6.0,<2` (2.x removed `mcp.server.fastmcp`, so a fresh install without `uv.lock` could not start). Tool modules import the SDK through `utils/mcp_compat.py`, so `lacuna scan` runs even when the MCP SDK is missing or incompatible.
- **Scoped scans**: `--changed` and `--file` never write `findings.json`; they write `.lacuna/findings.scoped.json` with a `scope` field (`{"changed": ref}` or `{"file": path}`).
- **Skip list**: dependency/build folder names (`build`, `dist`, `venv`, ...) are matched relative to the scan root, so a repo that lives under such a folder is scanned. A scan that checked no files exits 2 instead of passing.
- **LG-01/LG-02**: commands are read token by token (shlex) instead of line by line. Now caught: `|| :`, `|| echo ...`, `; true`, `set +e` ... `exit 0`, backslash-continued commands, pipefail only in a comment. No longer flagged: `command -v ruff >/dev/null || exit 1`, quoted text, comments, `| tee log; exit ${PIPESTATUS[0]}`. Both rules are **advisory** (not blocking) until a full shell parser lands.
- **Workflows**: LG-01/LG-02 run on `run:` steps in `.github/workflows/*.yml` (`shell: bash` counts as pipefail); `continue-on-error: true` on a test step is LG-02.

### New Features

- **`lacuna report`**: writes a standalone HTML trend report (default `.lacuna/reports/trend.html`, `--output PATH` to change) from `.lacuna/index.json` and the run files: summary header, inline SVG chart of blocking (red) and advisory (blue) findings per run, run table with ▲/▼ deltas and duration, and findings new or fixed since the first run. No scripts or external assets; follows `prefers-color-scheme`; fits mobile. Empty index gives a "no data" page; a missing or malformed index exits 2.
- **Run history and index**: every full `lacuna scan` saves `.lacuna/runs/YYYY-MM-DD-HHMMSS.json` (named for the scan start time) and appends a row (timestamp, file, total, blocking, advisory, duration_ms) to `.lacuna/index.json`. `--changed` and `--file` scans record nothing. A corrupt index is replaced, never fatal. `get_trend_report` now reads the index, so it needs no file paths (`load_run_history` still wins when used). `lacuna init` also creates `runs/` and an empty index.
- **`lacuna init`**: one-command project setup. Creates `.lacuna/` with empty `findings.json` and `baseline.json` and a starter `config.json` (`tool_profile: core`), and appends `.lacuna/` to `.gitignore`. No prompts; idempotent (never overwrites, lists skipped steps). Documented in the README quick start and `docs/guide/install.md`.

### Security

- `apply_test_skeleton` no longer overwrites files: it creates the test file with exclusive mode and returns an error if it exists (user tests and same-stem sources are safe).
- Generated test skeletons can no longer carry injected code: finding text is collapsed to one line, docstrings are emitted with `repr()`, names are reduced to identifiers, and apply mode refuses a source stem that is not a Python identifier.
- `lacuna scan --changed/--file` checks stale baseline entries against the whole repo, so a scoped CI run no longer fails on out-of-scope baseline entries.
- `--update-baseline` with `--changed` or `--file` is refused (exit 2) instead of deleting accepted fingerprints for other files.
- `lacuna scan --file` no longer overwrites `.lacuna/findings.json`; findings and baseline files are written atomically (temp file + `os.replace`).
- `pyproject.toml` notes the 8 advisories against the locked `mcp` 1.27.0 (fixed in 2.2.0); the major-version upgrade is tracked separately.

### Documentation

- New `docs/guide/methodology.md`: why the six gap types, the local gate rules LG-01 to LG-06 and R-QPS exist, with examples, and how the weighted priority score and tiers are built. Linked from the README and the guide index.
- README reshaped into a ~600-word landing page with badges and a doc index. Full content moved to `docs/guide/` (install, scan CLI, detection rules, MCP tools, credits) with a guide index. New `docs/guide/kiro-rails-integration.md` mirrors the Kiro Rails side. Scan CLI page notes planned run history (`.lacuna/runs/`) and `trend.html` reports.
- README rewritten for v1.0: `lacuna scan` CLI, scan modes, contract v1.0 (findings.json, hints, exit codes, baseline ratchet), local gate audit, tool profiles, install. Architecture doc gains the scan pipeline and profile-based registration.

## v1.0 — 2026-12-30

### New Features

- **Local gate audit (A4)**: `audit_local_gates` checks Makefile, shell scripts, git hooks, `.ci-config`, test fixtures and app tsconfigs. LG-01 (pipe without pipefail) and LG-02 (`|| true` or /dev/null) are blocking; LG-03 (skip in connection except), LG-04 (test-count baseline below 80%), LG-05 (function-scoped schema fixture) and LG-06 (tsconfig without strict) are advisory. `_execute_full_audit` and `lacuna scan` now include the local gate audit.
- **Core tool profile (A5)**: `LACUNA_PROFILE=core` (default) exposes exactly `scan`, `summary`, `list_findings`, `get_finding`, `explain_rule`. `LACUNA_PROFILE=full` keeps all 79 tools. The instruction validator passes in both profiles.

- **`lacuna scan` CLI** (contract v1.0): model-free scan command beside the MCP server. Writes `.lacuna/findings.json` sorted by fingerprint with no timestamps, prints three-line hints, supports `--changed`, `--file`, `--format`, `--max-hints`, `--baseline` and a shrink-only `--update-baseline`. Exit 0 clean, 1 new blocking finding or stale baseline, 2 tool error.
- **Stable fingerprints**: every finding now carries the first 12 hex of SHA-256 over rule ID, repo-relative path and symbol/test name. `compare_runs` matches on fingerprint and falls back to title for pre-v1.0 exports.
- **Hints on every finding**: `Finding` gains `rule_id`, `why`, `fix`, `fingerprint`, `location`, `blocking` and `source`. Bundled Semgrep rules now carry a `fix` template. Empty `why`/`fix` is rejected before export.
- **Full audit runs the CI audit**: `_execute_full_audit` now includes Phase 7 alongside stack detection, inventory, mapping, gap detection and scoring.

## v0.3.1 — 2026-05-21

### New Features

- **Mutation testing guidance** (`get_mutation_testing_commands`): Language-specific install/run/report commands for mutmut, Stryker, PIT, Stryker.NET, Infection
- **Benchmark guidance** (`get_benchmark_commands`): Commands for pytest-benchmark, vitest bench, JMH, go test -bench, criterion
- **Fuzz/property testing guidance** (`get_fuzz_testing_commands`): Setup for Hypothesis, fast-check, jqwik, go test -fuzz, cargo-fuzz, libFuzzer with examples
- **Flakiness fix guidance** (`get_flakiness_fix_guidance`): Root-cause-specific remediation based on Luo et al. taxonomy (timing, concurrency, shared_state, network, ordering)
- **Run trend tracking** (`load_run_history`, `get_trend_report`): Multi-run analysis with velocity assessment, gap type distribution, persistent findings
- **Incidental coverage detection**: `detect_gaps` now flags files covered only by non-targeting tests as WEAK findings
- **Export templates**: `suggested_test_templates` now populated in export JSON when suggest mode is used
- **Semgrep rules**: 12 bundled anti-pattern rules (8 Python, 4 JS/TS) with `run_semgrep_rules` tool

### Stats

- 76 tools (was 70), 411 tests (was 370)

## v0.3.0 — 2026-05-20

### Breaking Changes

- **NOW tier threshold lowered from 4.0 to 3.5**. Findings previously classified as NEXT (score 3.5-3.99) will now be classified as NOW. CI pipelines gating on NOW-tier counts will see increased counts without new gaps being found.

### New Features

- **Priority modifiers** (spec-21): 5 context-aware score modifiers (+/-0.5) that adjust priority based on git diff, flakiness, CI artifacts, auto-generated code, and architecture scope. New tools: `add_modifier_to_finding`, `remove_modifier_from_finding`, `list_priority_modifiers`
- **Enriched export schema** (spec-22): JSON export now includes `schema_version`, `detected_stack`, `inventory`, `remediation_plan`, and `pr_checklist` as top-level objects alongside findings
- **Per-test coverage context** (spec-23): Ingest coverage.py JSON with `show_contexts=true` for per-test line attribution. Detect incidental coverage. New tools: `ingest_per_test_coverage`, `get_tests_covering_file`, `list_incidentally_covered_files`, `get_per_test_coverage_instructions`
- **CI linter integration** (spec-25): Run external CI linters (actionlint, glab ci lint, circleci config validate) as subprocesses with graceful skip when unavailable. New tool: `lint_ci_config`
- **AST-based analysis** (spec-24): Tree-sitter integration for import-based test classification, test-to-code mapping, and anti-pattern detection. Optional `[ast]` extras group. New tools: `classify_test_by_ast`, `build_ast_test_map`, `detect_test_anti_patterns`

### Infrastructure

- Added `[project.optional-dependencies] ast` extras group (tree-sitter + language grammars)
- Updated the agent steering toolkit to v0.6.0 (new review prompts, security hooks, steering files)
- Added product direction paper and 5 new specs (21-25) with roadmap milestones 7-8
- 69 tools total (was 58), 370 tests (was 296)

## 2026-04-17

### Code Review Refactors (Phase 2: F-02, F-04)

- **F-02**: Extracted `FindingStore` class in utils/finding_store.py. Replaced 3 separate finding stores in gap_detector, deep_checks, ci_auditor with shared store instances. Module-level `_findings` aliases preserved for backward compatibility
- **F-04**: Extracted `generate_test_skeleton()` in utils/test_skeleton.py. Replaced inline test code generation in suggest_mode and apply_mode with shared utility

### Code Review Refactors (Phase 1 + F-01)

- **F-03**: Centralized tier thresholds - `TIER_NOW_THRESHOLD`, `TIER_NEXT_THRESHOLD`, `classify_tier()` in scoring_engine.py. Replaced 8 inline magic numbers across 3 files
- **F-07**: Moved flaky regex to module-level `_FLAKY_PATTERNS` constant in deep_checks.py
- **F-09**: Moved `FileCoverage` dataclass from tools/coverage_analyzer.py to models/coverage_models.py
- **F-05/F-10**: Added `_clear_all_state()` and shared autouse fixture in tests/conftest.py. Removed individual `_reset` fixtures from 12 test files
- **F-01**: Extracted `SequentialIdGenerator` class in utils/id_generator.py. Replaced 5 copy-pasted ID generators across gap_detector, deep_checks, ci_auditor, test_inventory
- **Deferred**: F-02 (FindingStore) and F-04 (shared test skeleton) deferred to separate PRs
- **Code review**: Full review document at docs/architecture/code-review-2026-04-17.md

### v0.1.1 Post-Release Polish

- **README.md**: Comprehensive rewrite - intro, quick start, how it works with Mermaid diagram, gap types table, R-QPS methodology, scoring formula, three modes, output format, coverage support, full 58-tool list
- **execute_full_audit**: New MCP tool for CI pipelines - runs phases 1-2-3-5-8 non-interactively, returns full audit summary
- **Integration tests**: 11 tests via FastMCP.call_tool covering tool registration, CRUD, scoring, and full mini workflow
- **.gitignore**: Added .lacuna/, *:Zone.Identifier; removed tracked Zone.Identifier file
- **Instruction validator**: Confirmed 58/58 tools documented, zero drift
- **Tests**: 296 total (282 unit + 11 integration + 3 execute_full_audit)

### spec-20-diff-between-runs (Complete)

- **tools/diff_between_runs.py**: Load previous findings JSON, title-based comparison, delta report (new/resolved/persisting with score changes). 2 MCP tools
- **Tests**: 8 unit tests, all passing

### spec-19-apply-mode (Complete)

- **tools/apply_mode.py**: Plan-then-execute pattern for writing test files. Mode gate (requires audit_mode=apply), target path computation, test file generation. 2 MCP tools. Only writes test files, never modifies source
- **Tests**: 9 unit tests, all passing

### spec-18-suggest-mode (Complete)

- **tools/suggest_mode.py**: Draft test skeletons (language-aware: Python/JS/TS), fixture designs (framework-aware: pytest/jest), CI improvement YAML snippets. 3 MCP tools. All output is markdown - never writes files
- **Tests**: 11 unit tests, all passing

### Architecture Documentation

- **docs/architecture/architecture.md**: Comprehensive architecture doc with 10 Mermaid diagrams covering system overview, package structure, 8-phase workflow, data flow, state management, tool registration pattern, phase completion auto-detection, scoring formula, R-QPS classification, and output format

### Commenting Standards Pass (Complete)

- Applied detailed commenting standards to all 19 source files
- Module docstrings: added architecture role paragraphs, key design decisions, internal flow descriptions
- Function docstrings: added justification (why it exists), side effects, raises, cross-module references
- State variables: documented constraints, valid ranges, lifecycle, mutation strategy
- Inline comments: added why-not-what explanations, cross-module relationship notes, threshold rationale
- Zero logic changes - comments and docstrings only

### spec-17-audit-plan (Complete)

- **tools/audit_plan.py**: Master plan generation with code detection, full 8-phase plan with tool sequences, getting started guide. 1 MCP tool
- **Tests**: 6 unit tests, all passing

### spec-16-exporter (Complete)

- **utils/comprehensive_exporter.py**: JSON + Markdown export to .lacuna/ with timestamps, findings-only JSON for CI diffing. 2 MCP tools
- **Tests**: 11 unit tests, all passing

### spec-15-remediation-planner (Complete)

- **tools/remediation_planner.py**: NOW/NEXT/LATER remediation plan, test templates for top findings, PR checklist, assumptions management. 5 MCP tools
- **Tests**: 12 unit tests, all passing

### spec-14-ci-auditor (Complete)

- **tools/ci_auditor.py**: CI config analysis checking for matrix strategy, artifact upload, fail-fast, coverage steps. 3 MCP tools. Keyword-based checks against CI YAML content
- **Tests**: 9 unit tests, all passing

### spec-10 through 13: deep_checks (Complete)

- **tools/deep_checks.py**: 5 analyzers (mutation gaps, flakiness, performance, fuzz/property, data/env isolation) using regex pattern matching against inventory and coverage data. 5 MCP tools. Separate _deep_check_findings state
- **utils/state_collector.py**: Updated _collect_deep_checks
- **Tests**: 13 unit tests, all passing

### spec-09-scoring-engine (Complete)

- **tools/scoring_engine.py**: Weighted priority formula (0.30*risk + 0.20*usage + 0.15*complexity + 0.15*testability + 0.20*roi), configurable weights with sum validation, score_all_findings with NOW/NEXT/LATER tier labels. 3 MCP tools
- **Tests**: 10 unit tests, all passing

### spec-08-gap-detector (Complete)

- **tools/gap_detector.py**: Auto-detection (unmapped sources, low coverage, weak branches), full CRUD on findings, list with filters. 8 MCP tools. Creates Finding objects with evidence and R-QPS tags
- **utils/state_collector.py**: Updated _collect_findings to read from gap_detector
- **Tests**: 18 unit tests, all passing

### spec-07-finding-models (Complete)

- **models/finding_models.py**: GapType (6), FindingCategory (9), Confidence (3) enums + Evidence, RQPSTags, Finding models with Field descriptions
- **tools/data_model_types.py**: Added GapType, FindingCategory, Confidence to registry
- **Tests**: 16 unit tests, all passing

### spec-06-coverage-analyzer (Complete)

- **tools/coverage_analyzer.py**: Cobertura XML parser (xml.etree), LCOV parser, format auto-detection from content, static test-to-code mapping via naming conventions, query tools (summary table, uncovered files, weakly-covered files), clear. 6 MCP tools. FileCoverage dataclass for per-file coverage data
- **utils/state_collector.py**: Updated _collect_coverage to read live data from coverage_analyzer
- **Tests**: 26 unit tests, all passing

### spec-05-test-inventory (Complete)

- **models/inventory_models.py**: TestLevel (9), TestSize (3) enums + TestEntry, SourceEntry, InventorySummary models
- **tools/test_inventory.py**: 7 MCP tools - run_inventory_scan with file classification (test level/size detection, CI/coverage discovery), add/list/get/clear. Scan uses regex patterns for test detection, directory-name heuristics for level classification
- **tools/data_model_types.py**: Added TestLevel, TestSize to enum registry
- **utils/state_collector.py**: Updated _collect_inventory to read live data from test_inventory module
- **Tests**: 38 unit tests (16 models, 22 tools), all passing

### spec-04-data-model-types (Complete)

- **tools/data_model_types.py**: Enum registry pattern, `list_data_models` and `get_data_model_types` MCP tools for LLM enum discovery
- **Tests**: 9 unit tests, all passing

### spec-03-step-orchestrator (Complete)

- **utils/state_collector.py**: `get_state_summary()` aggregates state from all tool modules with lazy imports, placeholder collectors for future phases
- **tools/step_orchestrator.py**: PHASES dict (8 phases), actionable guidance per phase (objective, steps, tools, outputs), completion auto-detection from state, phase advancement with cap at 8, visual progress report with status icons. 4 MCP tools: get_current_phase_status, advance_phase, follow_audit_plan, get_audit_progress
- **server.py**: Wired step_orchestrator module, updated SERVER_INSTRUCTIONS with workflow navigation tools
- **Tests**: 26 unit tests (5 state_collector, 21 step_orchestrator), all passing

### spec-02-project-context (Complete)

- **models/project_models.py**: Language (11), TestRunner (9), CISystem (7), AuditMode (3) enums + ProjectContext Pydantic model with Field descriptions
- **tools/project_context.py**: 5 MCP tools (set/get/clear/validate/detect), file-presence stack detection heuristics, in-place state reset pattern
- **server.py**: Wired project_context module, updated SERVER_INSTRUCTIONS with Phase 1 tools
- **Tests**: 44 unit tests (22 models, 22 tools), all passing

### spec-01-server-skeleton (Complete)

- **server.py**: FastMCP server with `TOOL_MODULES` registration loop, `SERVER_INSTRUCTIONS`, startup validation via `_validate_server()`, stdio transport entry point
- **utils/file_utils.py**: `ensure_lacuna_dir()` creates `.lacuna/` output directory, `detect_code_in_directory()` glob-based code file detection with configurable patterns
- **validation/instruction_validator.py**: `validate_instructions_against_tools()` catches drift between tool registry and instructions, `generate_tool_documentation()` auto-generates markdown from docstrings
- **Tests**: 16 unit tests (10 file_utils, 6 instruction_validator), all passing
- **Dev deps**: Added ruff, pytest, pytest-asyncio
- **README.md**: Created for hatchling build

### Project Initialization

- **Master spec**: Created comprehensive master spec (`docs/architecture/master-spec.md`) with 13 sections covering vision, design principles, architecture, 8-phase workflow, data models, 50+ MCP tools, R-QPS methodology, scoring formula, output contract, agent prompt design, external tool integration, and 20-spec roadmap
- **Design decisions**: Resolved all 8 open design questions - hybrid file reading, server-side coverage parsing, in-memory state, language-agnostic from day 1, interactive-only v1, standalone server, keep current name, design for diff but defer
- **Project skeleton**: Created pyproject.toml (Python 3.12+, mcp[cli], pydantic, loguru), package structure (`lacuna_mcp_server/` with models/, tools/, utils/, validation/), server.py stub, run_server.py, tests/ skeleton

### Kiro Specs (Milestone 1)

- **spec-01-server-skeleton**: FastMCP server setup, register_tools pattern, instruction validator, file_utils
- **spec-02-project-context**: Project context models (Language, TestRunner, CISystem, AuditMode enums + ProjectContext), stack detection, 5 tools
- **spec-03-step-orchestrator**: 8-phase workflow definitions, guidance, completion auto-detection, state collector

### Steering & Infrastructure

- Customized engineering-standards.md for Python MCP server (FastMCP, uv, pytest, Pydantic v2)
- Customized project-conventions.md (uv-only deps, .lacuna/ output, loguru stderr, MCP conventions)
- Customized naming-conventions.md for Python (snake_case, test_ prefix)
- Integrated kiro-project-starter scaffolding (hooks, prompts, templates, agents, docs taxonomy)
- Created roadmap.md with 6 milestones and 20 specs

### kiro-project-starter Improvements (backported from viewgraph)

- Consolidated changelog hooks into single `beforeCommit` trigger
- Added Observability-First Design, Spec Quality Standards, API Versioning sections
- Added versioning.md (generic semver + release process)
- Added review-maintainability.md prompt (30-point audit)
- Updated tasks-template-tdd.md with Architecture References and Testing Strategy
- Made comment-standards-check language-agnostic
