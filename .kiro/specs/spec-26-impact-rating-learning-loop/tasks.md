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

## Phase 1: Rate

- [ ] See design.md section 8

## Phases 2 to 6

- [ ] See design.md section 8
