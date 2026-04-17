"""Lacuna MCP Server implementation.

This module provides the core MCP server for testing gap analysis.
It registers all tool modules and runs the server via stdio transport.
Architecture mirrors threat-modeling-mcp-server: each tool module exports
a register_tools(mcp) function that decorates handlers with @mcp.tool().
"""

import os
import sys

from loguru import logger
from mcp.server.fastmcp import FastMCP

# Set up logging - stderr only, never stdout (stdout is JSON-RPC)
logger.remove()
logger.add(sys.stderr, level=os.getenv("FASTMCP_LOG_LEVEL", "WARNING"))

SERVER_INSTRUCTIONS = """
# Lacuna MCP Server

This server provides tools for auditing test quality and identifying testing gaps.
Lacuna: "a gap or missing piece" - finds what's missing in your test suite.

## Usage

Use `get_audit_plan` to start a guided audit, or call individual phase tools.
"""

SERVER_DEPENDENCIES = ["pydantic"]

# Create MCP server instance
mcp: FastMCP = FastMCP(
    "lacuna-mcp-server",
    instructions=SERVER_INSTRUCTIONS,
    dependencies=SERVER_DEPENDENCIES,
)

# Tool modules will be imported and registered here as they are built.
# Pattern: module.register_tools(mcp)


def main():
    """Run the Lacuna MCP server."""
    logger.info("Starting Lacuna MCP Server")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
