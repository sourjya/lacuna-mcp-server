# Lacuna MCP Server - Roadmap

> Last updated: 2026-04-17

## Milestone 1: Foundation (MVP) - Current

| Spec | Status | Description |
|------|--------|-------------|
| [spec-01-server-skeleton](.kiro/specs/spec-01-server-skeleton/) | Complete | FastMCP server, register_tools, instruction validator, file_utils |
| [spec-02-project-context](.kiro/specs/spec-02-project-context/) | Complete | Project context models, stack detection, set/get/validate tools |
| [spec-03-step-orchestrator](.kiro/specs/spec-03-step-orchestrator/) | Complete | 8-phase workflow, guidance, completion tracking, state collector |
| spec-04-data-model-types | Not specced | Enum lookups for all models |

## Milestone 2: Inventory & Mapping

| Spec | Status | Description |
|------|--------|-------------|
| spec-05-test-inventory | Not specced | Scan, classify, CRUD test/source entries |
| spec-06-coverage-analyzer | Not specced | Coverage report parsing, static mapping, summary |

## Milestone 3: Gap Detection

| Spec | Status | Description |
|------|--------|-------------|
| spec-07-finding-models | Not specced | Finding, GapType, Evidence, RQPSTags models |
| spec-08-gap-detector | Not specced | R-QPS classification, CRUD findings |
| spec-09-scoring-engine | Not specced | Priority formula, weights, modifiers |

## Milestone 4: Deep Checks

| Spec | Status | Description |
|------|--------|-------------|
| spec-10-deep-mutation | Not specced | Mutation testing gap analysis |
| spec-11-deep-flakiness | Not specced | Flaky test detection |
| spec-12-deep-perf-fuzz | Not specced | Performance + fuzz/property gaps |
| spec-13-deep-data-env | Not specced | Data/environment isolation audit |
| spec-14-ci-auditor | Not specced | CI config analysis |

## Milestone 5: Output & Remediation

| Spec | Status | Description |
|------|--------|-------------|
| spec-15-remediation-planner | Not specced | Fix suggestions, templates, PR checklist |
| spec-16-exporter | Not specced | JSON + Markdown export to .lacuna/ |
| spec-17-audit-plan | Not specced | Master plan generation, full-audit execution |

## Milestone 6: Polish & Modes

| Spec | Status | Description |
|------|--------|-------------|
| spec-18-suggest-mode | Not specced | Draft test skeletons, fixture designs |
| spec-19-apply-mode | Not specced | Write fixes within authorised scope |
| spec-20-diff-between-runs | Not specced | Run comparison, delta reporting |

## Architecture Decisions

| ADR | Description |
|-----|-------------|
| (none yet) | |

## Key Documents

- [Master Spec](docs/architecture/master-spec.md) - Full system design
- [Research](docs/ideas/Designing%20an%20Agent-Friendly%20Prompt%20and%20Workflow%20for%20Test%20Gap%20Discovery.md) - Testing gap methodology research
