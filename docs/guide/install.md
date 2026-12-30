# Install

[Back to the README](../../README.md) · [Guide index](README.md)

How to install the `lacuna` CLI and connect the `lacuna-mcp-server` to your AI coding tool.

## Requirements

Requires Python 3.12+. Use a virtual environment.

## Install the package

```bash
python -m venv .venv && source .venv/bin/activate
pip install git+https://github.com/sourjya/lacuna-mcp-server.git
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv pip install git+https://github.com/sourjya/lacuna-mcp-server.git
```

Both commands install the `lacuna` and `lacuna-mcp-server` console scripts. For tree-sitter test classification add the `ast` extra:

```bash
pip install "lacuna-mcp-server[ast] @ git+https://github.com/sourjya/lacuna-mcp-server.git"
```

The package is not on PyPI yet; once it is, `pip install lacuna-mcp-server` will work too.

For development, clone and run `uv sync` (see [Development](#development)).

## Set up a project

Run `lacuna init` once in the project root:

```bash
cd your-project
lacuna init
```

```
┌  Lacuna initialized
│
◇  Created .lacuna/ directory
◇  Created .lacuna/runs/ directory
◇  Created .lacuna/findings.json
◇  Created .lacuna/baseline.json
◇  Created .lacuna/config.json
◇  Created .lacuna/index.json
◇  Added .lacuna/ to .gitignore
│
◇  Next: run `lacuna scan` to find testing gaps
│
└  Done
```

It creates `.lacuna/` with an empty `findings.json`, an empty `baseline.json` a starter `config.json` (`tool_profile: core`), an empty run index `index.json` and a `runs/` folder for scan history, and appends `.lacuna/` to `.gitignore` (creating the file if needed). It asks no questions. Re-running it is safe: existing files are never overwritten, and each step already done is listed as `Skipped`. Then run `lacuna scan` (see [The `lacuna scan` CLI](scan-cli.md)).

## Connect the MCP server

The examples use `uvx`, which installs the server from GitHub on first run. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first.

The server has two tool profiles, picked with `LACUNA_PROFILE`: `core` (7 tools, default) and `full` (73 tools, the guided audit). See [MCP tools](mcp-tools.md) for what each does.

<details open>
<summary><b>Kiro CLI</b></summary>

```bash
kiro-cli mcp add --name lacuna --command uvx \
  --args "--from git+https://github.com/sourjya/lacuna-mcp-server.git lacuna-mcp-server"
```
</details>

<details>
<summary><b>Kiro IDE, Claude Desktop, Cline, Cursor or any MCP client</b></summary>

Add to your client's MCP config (Kiro: `~/.kiro/settings/mcp.json` or `.kiro/settings/mcp.json`; Claude Desktop: `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/sourjya/lacuna-mcp-server.git",
        "lacuna-mcp-server"
      ],
      "env": { "LACUNA_PROFILE": "core" }
    }
  }
}
```

Set `"LACUNA_PROFILE": "full"` for the guided audit. Restart the client after editing.
</details>

<details>
<summary><b>Local clone</b></summary>

```json
{
  "mcpServers": {
    "lacuna": {
      "command": "uv",
      "args": ["--directory", "/path/to/lacuna-mcp-server", "run", "lacuna-mcp-server"]
    }
  }
}
```
</details>

## Development

```bash
git clone https://github.com/sourjya/lacuna-mcp-server.git
cd lacuna-mcp-server
uv sync                 # dev dependencies (pytest, ruff)
uv sync --extra ast     # optional tree-sitter support

uv run pytest           # tests
uv run ruff check lacuna_mcp_server/ tests/
uv run lacuna scan .    # scan this repo
uv run lacuna-mcp-server
```

## Code layout

See [docs/architecture/architecture.md](../architecture/architecture.md) for system overview, data flow, state management and the R-QPS methodology.

- `cli.py` / `scan.py`: the `lacuna scan` CLI and contract v1.0 (findings file, hints, baseline, exit codes)
- `init.py`: `lacuna init`, the idempotent project bootstrap
- `core_tools.py`: the 5-tool `core` profile
- `server.py`: MCP server; picks the profile from `LACUNA_PROFILE`
- `tools/`: tool modules following the `register_tools(mcp)` pattern, including `local_gate_auditor.py`
- `models/`: Pydantic models (project, inventory, finding, coverage)
- `utils/`: shared utilities (fingerprints, finding store, export, file ops)
- `rules/`: bundled Semgrep rules for anti-pattern detection
- `validation/`: checks every registered tool is documented in the server instructions
