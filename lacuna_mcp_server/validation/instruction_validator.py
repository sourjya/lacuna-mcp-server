"""Instruction validator for the Lacuna MCP server.

Ensures every registered MCP tool is documented in SERVER_INSTRUCTIONS.
Runs at server startup to catch drift between tool registration and the
instructions string the LLM receives. Without this, the LLM may not know
a tool exists, or may reference a tool that was removed.

Mirrors the threat-modeling-mcp-server's validation pattern.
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

    Args:
        instructions: The SERVER_INSTRUCTIONS string shown to the LLM.
        mcp: The FastMCP server instance with registered tools.

    Returns:
        List of tool names not found in the instructions. Empty means all good.
    """
    tools = mcp._tool_manager._tools
    return [name for name in tools if name not in instructions]


def generate_tool_documentation(mcp: FastMCP) -> str:
    """Auto-generate markdown documentation from registered tool docstrings.

    Useful for bootstrapping or auditing the SERVER_INSTRUCTIONS string.
    Produces a markdown section per tool with its name and description.

    Args:
        mcp: The FastMCP server instance with registered tools.

    Returns:
        Markdown string documenting all registered tools.
    """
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
