# Lacuna guide

[Back to the README](../../README.md)

The full Lacuna documentation, one topic per page. Read them in this order if you are new; jump to any page if you are not.

| # | Page | What you will find |
|---|------|--------------------|
| 1 | [Install](install.md) | How to install the `lacuna` CLI with pip or uv, and how to connect the MCP server to Kiro, Claude Desktop, Cline, Cursor or any MCP client. Also covers the development setup and code layout. |
| 2 | [The `lacuna scan` CLI](scan-cli.md) | Every flag, the three scan modes, exit codes and the 3-line hint format. Defines the v1.0 `findings.json` contract, the baseline ratchet, output files, the run history (`runs/`, `index.json`) and the `lacuna report` HTML trend report. |
| 3 | [Detection rules](rules.md) | The rule registry: every rule ID with its gap type, risk, fix, files checked and whether it blocks. Explains R-QPS tagging and how the priority score picks NOW, NEXT and LATER. |
| 3a | [Detection methodology](methodology.md) | The reasoning behind the rules: a real example for each gap type, what each local gate rule catches and why none blocks in v1.0.1, where R-QPS comes from, and why a weighted priority score beats a single severity. |
| 3b | [Pillars](pillars.md) | Every check grouped by the pillar it serves (Risk, Quadrant, Pyramid, Size, Trust), with the question it asks, how it helps and which checks are planned. Generated from `lacuna_mcp_server/rules/registry.json`. |
| 4 | [MCP server tools](mcp-tools.md) | The `core` and `full` tool profiles, the guided 8-phase audit, the review, suggest and apply modes, coverage report formats and the list of all 79 tools. |
| 5 | [Lacuna and Kiro Rails](kiro-rails-integration.md) | How Lacuna pairs with Kiro Rails: Kiro Rails prevents test defects, Lacuna detects the ones that got in. Includes a rule-by-rule map and setup for using both. |
| 6 | [Credits](credits.md) | The testing research behind R-QPS (risk-based testing, the Agile Testing Quadrants, the test pyramid, Google test sizes) and the phased-audit pattern. |
