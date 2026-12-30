"""Optional import of the MCP SDK names the tool modules use.

Architecture role: every tool module defines a `register_*` function that
takes a FastMCP server and annotates tool parameters with Context. The same
modules also hold the deterministic detectors that `lacuna scan` runs. If
each module imported `mcp.server.fastmcp` directly, the scan CLI could not
start without a compatible MCP SDK (mcp 2.x removed `mcp.server.fastmcp`).

Tool modules import Context and FastMCP from here instead. When the SDK is
present these are the real classes, so FastMCP can still resolve the
`ctx: Context` annotations from module globals at registration time. When
it is absent they are None: the scan path never touches them, and only the
MCP server (server.py, which imports the SDK directly) needs them.

See also: tests/unit/test_scan_without_mcp.py
"""

from __future__ import annotations

try:
    from mcp.server.fastmcp import Context, FastMCP
except ImportError:  # The scan CLI runs without the MCP SDK; see module docstring.
    Context = None
    FastMCP = None

__all__ = ["Context", "FastMCP"]
