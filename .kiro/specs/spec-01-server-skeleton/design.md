# spec-01-server-skeleton: Design

## Architecture

```
lacuna_mcp_server/
├── __init__.py
├── server.py                    # FastMCP instance, tool registration, main()
├── models/                      # Empty __init__.py (populated by later specs)
├── tools/                       # Empty __init__.py (populated by later specs)
├── utils/
│   └── file_utils.py            # ensure_lacuna_dir(), detect_code_in_directory()
└── validation/
    └── instruction_validator.py # validate_instructions_against_tools()
```

## server.py

- Creates `FastMCP` instance with name `"lacuna-mcp-server"`
- `SERVER_INSTRUCTIONS` string listing all tools (updated as tools are added)
- `TOOL_MODULES` list of all tool modules for validation
- `register_tools(mcp)` called for each module
- `validate_server_instructions(mcp)` checks tools match instructions
- `main()` runs `mcp.run(transport="stdio")`

## validation/instruction_validator.py

Mirrors the threat-modeling server's pattern:
- `validate_instructions_against_tools(instructions, modules)` - checks every `@mcp.tool()` function name appears in the instructions string
- `generate_tool_documentation(modules)` - auto-generates tool docs from docstrings

## utils/file_utils.py

- `ensure_lacuna_dir(base_path)` - creates `.lacuna/` if missing, returns path
- `detect_code_in_directory(directory, patterns)` - glob-based code file detection (same as threat-modeling server)

## Data Flow

```
Client (Kiro/Cline) --stdio--> FastMCP server
                                  |
                                  ├── tool registration (startup)
                                  ├── instruction validation (startup)
                                  └── tool dispatch (runtime)
```

## Dependencies

- `mcp[cli]>=1.6.0` - FastMCP SDK
- `pydantic>=2.10.6` - data models
- `loguru>=0.7.0` - structured logging to stderr
