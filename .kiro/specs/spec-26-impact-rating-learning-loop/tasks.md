# Spec 26: Impact rating and learning loop - tasks

Phases from [design.md](design.md) section 8. One branch per phase.

## Before phase 0

- [x] ADR-002 covering the four choices (LCN-18)
- [x] Spec folder opened with the spec copied in (LCN-18)

## Phase 0: Measure (LCN-18)

- [x] RED then GREEN: T-01, T-03, T-04 in `tests/unit/test_impact_files.py`
- [x] `lacuna_mcp_server/impact/files.py`: source file set, "not read" line, areas
- [x] RED then GREEN: T-50, T-51 in `tests/unit/test_impact_history.py`
- [x] `lacuna_mcp_server/impact/history.py` and `lacuna impact score [--json]`
- [x] `tests/benchmark/repos.json` pinning the 9 repos
- [x] `scripts/run_benchmark.sh`, harness tested in `tests/integration/test_run_benchmark.py`
- [x] Scorer run on all 9 repos; totals in the changelog

## Phase 1: Rate (LCN-19)

- [x] RED then GREEN: facts in `tests/unit/test_impact_facts.py`
- [x] `lacuna_mcp_server/impact/facts.py`: the 10 fact kinds with lines
- [x] RED then GREEN: T-12, T-13, T-17 in `tests/unit/test_impact_rules.py`
- [x] `lacuna_mcp_server/impact/rules.py` and `lacuna_mcp_server/rules/impact_rules.json` (12 rules)
- [x] RED then GREEN: T-02, T-10, T-11, T-16, T-18, T-20 to T-23 in `tests/unit/test_impact_rate.py`
- [x] `lacuna_mcp_server/impact/rate.py` (`REACH_ENABLED = False`), `lacuna impact draft [--json]`
- [x] `impact` and `impact_source` on every finding (`tools/ranking.py`)
- [x] `lacuna impact score` reports level 5, level 4-5 and per-rule sets
- [x] `scripts/run_benchmark.sh` checks A1, A4, A8; all pass on 9 repos
- [x] `tests/benchmark/baseline.json` committed; S1: median level 5 lift 1.3094, continue

## Phases 2 to 6

- [ ] See design.md section 8
