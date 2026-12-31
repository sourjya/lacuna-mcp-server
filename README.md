# Lacuna MCP Server

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](COPYING)
[![GitHub tag](https://img.shields.io/github/v/tag/sourjya/lacuna-mcp-server?label=version)](https://github.com/sourjya/lacuna-mcp-server/releases)
[![GitHub last commit](https://img.shields.io/github/last-commit/sourjya/lacuna-mcp-server)](https://github.com/sourjya/lacuna-mcp-server/commits/main)

**Find the missing pieces in your test suite.**

Lacuna audits codebases for testing gaps: missing, weak, brittle or misconfigured tests (redundant and slow checks are planned), and CI or local gates that hide failures. Coverage percentages create false confidence. Teams ship code with 80%+ line coverage that still has no negative-path tests on critical logic, flaky tests masking regressions, and gates that swallow failures with `|| true`. Lacuna finds those gaps.

```
                 +--> lacuna scan ---------> .lacuna/findings.json + 3-line hints + exit code
Your repo -------|
                 +--> AI agent --> lacuna-mcp-server --> findings, guided audit, remediation plan
                                      |
                                      +--> reads your codebase (never writes in review mode)
                                      +--> parses coverage reports (Cobertura XML, LCOV)
                                      +--> classifies gaps using R-QPS methodology
```

All processing is local. No data leaves the machine, and `lacuna scan` makes no model or network calls.

## Install

Requires Python 3.12+.

```bash
pip install git+https://github.com/sourjya/lacuna-mcp-server.git
```

This installs the `lacuna` and `lacuna-mcp-server` commands. See [Install](docs/guide/install.md) for uv, the optional `ast` extra and MCP client setup.

## Quick start

```bash
lacuna init    # creates .lacuna/ and adds it to .gitignore; safe to re-run
lacuna scan
lacuna report  # optional: .lacuna/reports/trend.html, findings over time
lacuna impact draft  # optional: rate each source file's impact (1-5) from its code; writes nothing
lacuna impact init   # optional: confirm those levels with a few guided questions
lacuna impact score  # optional: fix history per source file (rate of security fixes per touch)
```

```
LG-02 misconfigured Makefile:2 [85bd1469f609]
why: The gate hides a failing command with `|| true` or discards its output to /dev/null.
fix: Remove `|| true` and the /dev/null redirect so the gate fails and prints the error.
```

The scan writes `.lacuna/findings.json` and exits `1` when a new blocking finding appears, so it works as a CI or pre-push gate.

## How it works

- **`lacuna scan` CLI:** a deterministic, model-free scan for CI pipelines, git hooks and editors. This is the primary interface. Scan a whole repo, only changed files, or one file.
- **`lacuna-mcp-server`:** an [MCP server](https://modelcontextprotocol.io/) your AI coding agent uses to read findings (`core` profile, 5 tools) or run a guided 8-phase audit (`full` profile, 73 tools).
- **Detection rules:** six gap types, local gate rules LG-01 to LG-06, and an impact x likelihood tier (NOW, NEXT, CHECK, LATER) on every finding. The [rule registry](docs/guide/rules.md) lists every rule with its risk, fix and whether it blocks. [Methodology](docs/guide/methodology.md) explains why each gap type and gate rule exists, and how R-QPS v2 ranking decides what to fix first.

## Works with your tool

| Tool | How |
|------|-----|
| Kiro CLI | `kiro-cli mcp add` |
| Kiro IDE | MCP config |
| Claude Desktop | MCP config |
| Cline | MCP config |
| Cursor | MCP config |
| Any MCP client | MCP config |
| CI, git hooks, editors | `lacuna scan` |

Commands and config snippets are in [Install](docs/guide/install.md#connect-the-mcp-server).

## Works alone, pairs with Kiro Rails

Lacuna works standalone. When paired with [Kiro Rails](https://github.com/sourjya/kiro-rails), the hooks and steering prevent the same defects Lacuna detects. They reinforce each other, but neither requires the other. See [Lacuna and Kiro Rails](docs/guide/kiro-rails-integration.md).

## Documentation

| Page | What you will find |
|------|--------------------|
| [Guide index](docs/guide/README.md) | All guide pages in a suggested reading order. Start here if you are new. |
| [Install](docs/guide/install.md) | pip and uv install, MCP setup for each client, development setup and code layout. |
| [The `lacuna scan` CLI](docs/guide/scan-cli.md) | Flags, scan modes, exit codes and hints. The v1.0 `findings.json` contract, baseline ratchet, run history and the `lacuna report` HTML trend report. |
| [Detection rules](docs/guide/rules.md) | Gap types, LG-01 to LG-06 and which block, R-QPS tags and priority tiers. |
| [Pillars](docs/guide/pillars.md) | Each check grouped by the R-QPS pillar (and Trust) it serves: what it asks, how it helps, and what is planned. Generated from the rule registry. |
| [Methodology](docs/guide/methodology.md) | Why the six gap types, the local gate rules and R-QPS exist, with examples, and how the priority score is built. |
| [MCP server tools](docs/guide/mcp-tools.md) | Tool profiles, the 8-phase audit, review/suggest/apply modes and all 73 tools. |
| [Lacuna and Kiro Rails](docs/guide/kiro-rails-integration.md) | How the two tools reinforce each other, with a rule-by-rule map. |
| [Credits](docs/guide/credits.md) | The testing research behind R-QPS and the phased audit. |
| [Architecture](docs/architecture/architecture.md) | System overview, data flow, state management and the R-QPS methodology. |

## License

MIT, see [COPYING](COPYING).
