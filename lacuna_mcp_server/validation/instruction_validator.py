"""Instruction validator for the Lacuna MCP server.

Ensures every registered MCP tool is documented in SERVER_INSTRUCTIONS.
Runs at server startup to catch drift between tool registration and the
instructions string the LLM receives. Without this, the LLM may not know
a tool exists, or may reference a tool that was removed.

Architecture role: This module is called once during server startup in
server.py, after all tool modules have been registered via their
register_tools(mcp) functions. It reads the FastMCP internal tool
registry and cross-checks it against the SERVER_INSTRUCTIONS string.
Any tool name missing from the instructions is reported as a warning,
prompting the developer to update the instructions before shipping.

Key design decisions:
- Uses simple string containment (name in instructions) rather than
  regex or structured parsing. This is intentionally loose - tool names
  just need to appear somewhere in the instructions text, whether in
  prose, bullet lists, or code blocks. False negatives are unlikely
  because tool names are unique identifiers.
- Accesses mcp._tool_manager._tools (private API) because FastMCP does
  not expose a public method to list registered tools. If the FastMCP
  SDK adds a public API in the future, this should be updated.
- generate_tool_documentation is a developer utility, not called at
  runtime. It bootstraps the SERVER_INSTRUCTIONS string when adding
  many tools at once.

Mirrors the threat-modeling-mcp-server's validation pattern.

See also: server.py where validate_instructions_against_tools is called.
See also: server.py SERVER_INSTRUCTIONS constant that is validated.
"""

from mcp.server.fastmcp import FastMCP


def validate_instructions_against_tools(
    instructions: str,
    mcp: FastMCP,
) -> list[str]:
    """Check that every registered tool name appears in the instructions string.

    Called at startup to ensure the LLM's instructions stay in sync with
    the actual tool registry. Returns tool names that are missing from
    the instructions so the developer can fix the drift.

    Justification: The LLM relies on SERVER_INSTRUCTIONS to know which
    tools are available and how to use them. If a tool is registered but
    not mentioned in the instructions, the LLM won't know to call it.
    Conversely, if a tool is removed but still referenced in instructions,
    the LLM will attempt calls that fail. This validator catches the
    first case; the second case is caught by the LLM receiving an error.

    Args:
        instructions: The SERVER_INSTRUCTIONS string shown to the LLM.
            This is the full text block that describes available tools
            and the audit workflow.
        mcp: The FastMCP server instance with registered tools. Tools
            are read from mcp._tool_manager._tools (private API).

    Returns:
        List of tool names not found in the instructions. Empty list
        means all registered tools are documented. The caller (server.py)
        logs warnings for any names in this list.
    """
    # Access the internal tool registry - no public API exists for this
    # in the current FastMCP SDK version.
    tools = mcp._tool_manager._tools
    return [name for name in tools if name not in instructions]


def generate_tool_documentation(mcp: FastMCP) -> str:
    """Auto-generate markdown documentation from registered tool docstrings.

    Useful for bootstrapping or auditing the SERVER_INSTRUCTIONS string.
    Produces a markdown section per tool with its name and description.

    Justification: When adding multiple tools at once (e.g., during
    initial development of a new phase), manually writing instructions
    for each tool is error-prone. This function generates a starting
    point that the developer can then edit into proper prose for the
    SERVER_INSTRUCTIONS constant.

    Args:
        mcp: The FastMCP server instance with registered tools. Tools
            are read from mcp._tool_manager._tools (private API).

    Returns:
        Markdown string documenting all registered tools, with one H2
        section per tool containing its description. Returns a "No tools
        registered" message if the registry is empty.
    """
    # Access the internal tool registry - same private API as
    # validate_instructions_against_tools above.
    tools = mcp._tool_manager._tools
    lines = ["# Registered Tools", ""]
    if not tools:
        lines.append("No tools registered.")
        return "\n".join(lines)
    for name, tool in tools.items():
        desc = tool.description or "No description."
        lines.append(f"## {name}")
        lines.append(f"{desc}")
        lines.append("")
    return "\n".join(lines)
