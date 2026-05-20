# Lacuna MCP Server - Roadmap

> Last updated: 2026-05-20

## Milestone 1: Foundation (MVP) - Current

| Spec | Status | Description |
|------|--------|-------------|
| [spec-01-server-skeleton](.kiro/specs/spec-01-server-skeleton/) | Complete | FastMCP server, register_tools, instruction validator, file_utils |
| [spec-02-project-context](.kiro/specs/spec-02-project-context/) | Complete | Project context models, stack detection, set/get/validate tools |
| [spec-03-step-orchestrator](.kiro/specs/spec-03-step-orchestrator/) | Complete | 8-phase workflow, guidance, completion tracking, state collector |
| spec-04-data-model-types | Complete | Enum lookups for all models |

## Milestone 2: Inventory & Mapping

| Spec | Status | Description |
|------|--------|-------------|
| spec-05-test-inventory | Complete | Scan, classify, CRUD test/source entries |
| spec-06-coverage-analyzer | Complete | Coverage report parsing, static mapping, summary |

## Milestone 3: Gap Detection

| Spec | Status | Description |
|------|--------|-------------|
| spec-07-finding-models | Complete | Finding, GapType, Evidence, RQPSTags models |
| spec-08-gap-detector | Complete | R-QPS classification, CRUD findings |
| spec-09-scoring-engine | Complete | Priority formula, weights, modifiers |

## Milestone 4: Deep Checks

| Spec | Status | Description |
|------|--------|-------------|
| spec-10-deep-mutation | Complete | Mutation testing gap analysis |
| spec-11-deep-flakiness | Complete | Flaky test detection |
| spec-12-deep-perf-fuzz | Complete | Performance + fuzz/property gaps |
| spec-13-deep-data-env | Complete | Data/environment isolation audit |
| spec-14-ci-auditor | Complete | CI config analysis |

## Milestone 5: Output & Remediation

| Spec | Status | Description |
|------|--------|-------------|
| spec-15-remediation-planner | Complete | Fix suggestions, templates, PR checklist |
| spec-16-exporter | Complete | JSON + Markdown export to .lacuna/ |
| spec-17-audit-plan | Complete | Master plan generation, full-audit execution |

## Milestone 6: Polish & Modes

| Spec | Status | Description |
|------|--------|-------------|
| spec-18-suggest-mode | Complete | Draft test skeletons, fixture designs |
| spec-19-apply-mode | Complete | Write fixes within authorised scope |
| spec-20-diff-between-runs | Complete | Run comparison, delta reporting |

## Milestone 7: Scoring & Export Enhancements

| Spec | Status | Description |
|------|--------|-------------|
| [spec-21-priority-modifiers](../../.kiro/specs/spec-21-priority-modifiers/) | Complete | Context-aware score modifiers (+/-0.5), NOW threshold 4.0 -> 3.5 |
| [spec-22-enriched-export](../../.kiro/specs/spec-22-enriched-export/) | Complete | Expanded JSON schema: detected_stack, inventory, remediation_plan, templates, checklist |

## Milestone 8: Deep Analysis & CI Linting

| Spec | Status | Description |
|------|--------|-------------|
| [spec-23-per-test-coverage](../../.kiro/specs/spec-23-per-test-coverage/) | Complete | Per-test line attribution via coverage.py dynamic contexts |
| [spec-24-ast-analysis](../../.kiro/specs/spec-24-ast-analysis/) | Complete | Tree-sitter/Semgrep for test classification, mapping, anti-pattern detection |
| [spec-25-ci-linter-integration](../../.kiro/specs/spec-25-ci-linter-integration/) | Complete | actionlint, glab ci lint, circleci config validate integration |

## Architecture Decisions

| ADR | Description |
|-----|-------------|
| (none yet) | |

## Key Documents

- [Master Spec](docs/architecture/master-spec.md) - Full system design
- [Research](docs/ideas/Designing%20an%20Agent-Friendly%20Prompt%20and%20Workflow%20for%20Test%20Gap%20Discovery.md) - Testing gap methodology research
- [Product Direction](docs/ideas/test-gap-mcp-product-direction.md) - Product direction paper v1.0
