# Kiro Specs Index

Specs for the lacuna-mcp-server. Each spec contains
`requirements.md`, `design.md`, and `tasks.md`.

---

## Spec Status Legend

- **Complete** - All tasks done, merged to main

---

## Milestone 1: Foundation

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 01 | [spec-01-server-skeleton](./spec-01-server-skeleton/) | Complete | FastMCP server, register_tools, instruction validator |
| 02 | [spec-02-project-context](./spec-02-project-context/) | Complete | Project context models, stack detection, 5 tools |
| 03 | [spec-03-step-orchestrator](./spec-03-step-orchestrator/) | Complete | 8-phase workflow, guidance, completion tracking |
| 04 | [spec-04-data-model-types](./spec-04-data-model-types/) | Complete | Enum lookups for all models |

## Milestone 2: Inventory & Mapping

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 05 | [spec-05-test-inventory](./spec-05-test-inventory/) | Complete | Scan, classify, CRUD test/source entries |
| 06 | [spec-06-coverage-analyzer](./spec-06-coverage-analyzer/) | Complete | Coverage report parsing, static mapping |

## Milestone 3: Gap Detection

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 07 | [spec-07-finding-models](./spec-07-finding-models/) | Complete | Finding, GapType, Evidence, RQPSTags models |
| 08 | [spec-08-gap-detector](./spec-08-gap-detector/) | Complete | R-QPS classification, CRUD findings |
| 09 | [spec-09-scoring-engine](./spec-09-scoring-engine/) | Complete | Priority formula, weights, tiers |

## Milestone 4: Deep Checks

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 10-13 | deep_checks | Complete | Mutation, flakiness, perf, fuzz, data/env |
| 14 | ci_auditor | Complete | CI config analysis |

## Milestone 5: Output & Remediation

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 15 | remediation_planner | Complete | Plan, templates, PR checklist, assumptions |
| 16 | exporter | Complete | JSON + Markdown export to .lacuna/ |
| 17 | audit_plan | Complete | Master plan generation |

## Milestone 6: Polish & Modes

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 18 | suggest_mode | Complete | Draft test skeletons, fixture designs |
| 19 | apply_mode | Complete | Write fixes within authorized scope |
| 20 | diff_between_runs | Complete | Run comparison, delta reporting |

## Milestone 7: Impact rating

| # | Spec | Status | Description |
|---|------|--------|-------------|
| 26 | [spec-26-impact-rating-learning-loop](./spec-26-impact-rating-learning-loop/) | Phase 0 done | File-level impact rating, history scorer, learning loop (ADR-002) |

---

## Related Documents

- [Roadmap](../../docs/roadmap/roadmap.md)
- [Master Spec](../../docs/architecture/master-spec.md)
- [Architecture](../../docs/architecture/architecture.md)
- [Code Review](../../docs/architecture/code-review-2026-04-17.md)
