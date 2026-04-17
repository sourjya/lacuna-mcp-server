# spec-01-server-skeleton: Requirements

## User Stories

1. **US-01**: As a developer, I can install the MCP server via `uv pip install` and run it with `lacuna-mcp-server` so that my AI coding agent can connect to it.
   - AC: `pyproject.toml` defines the entry point
   - AC: Server starts and accepts stdio connections
   - AC: Server responds to MCP `initialize` handshake

2. **US-02**: As a developer, I can see server instructions listing available tools so that the LLM knows what capabilities exist.
   - AC: `SERVER_INSTRUCTIONS` string documents all registered tools
   - AC: Instruction validator confirms every tool is documented

3. **US-03**: As a developer, I can see `.lacuna/` directory created in my project root when I export results so that audit outputs are persisted.
   - AC: Export tools create `.lacuna/` if it doesn't exist
   - AC: Files are timestamped

## Non-Functional Requirements

- NFR-01: Server startup < 2 seconds
- NFR-02: Zero external network calls - all processing is local
- NFR-03: Logging to stderr only (stdout reserved for JSON-RPC)

## Out of Scope

- Actual tool implementations (covered by subsequent specs)
- CI integration
- Auto-persist state
