"""Tests for lacuna_mcp_server.validation.instruction_validator.

Covers validate_instructions_against_tools() which ensures every registered
MCP tool is documented in the SERVER_INSTRUCTIONS string, and
generate_tool_documentation() which auto-generates docs from tool docstrings.

The validator runs at server startup to catch drift between tool registration
and the instructions the LLM sees.
"""

from types import ModuleType

from mcp.server.fastmcp import FastMCP

from lacuna_mcp_server.validation.instruction_validator import (
    generate_tool_documentation,
    validate_instructions_against_tools,
)


def _make_server_with_tool() -> FastMCP:
    """Create a minimal FastMCP server with one registered tool.

    Helper to avoid repeating server setup across tests.
    Returns a server with a single tool named 'example_tool'.
    """
    mcp = FastMCP("test-server")

    @mcp.tool()
    async def example_tool() -> str:
        """An example tool for testing."""
        return "ok"

    return mcp


def _make_module_with_register(mcp: FastMCP) -> ModuleType:
    """Create a fake module that has a register_tools function.

    Simulates the register_tools(mcp) pattern used by all tool modules.
    The function registers a tool named 'module_tool' on the given server.
    """
    mod = ModuleType("fake_module")

    def register_tools(server: FastMCP) -> None:
        @server.tool()
        async def module_tool() -> str:
            """A tool registered via module pattern."""
            return "ok"

    mod.register_tools = register_tools  # type: ignore[attr-defined]
    return mod


# ──────────────────────────────────────────────
# validate_instructions_against_tools
# ──────────────────────────────────────────────


class TestValidateInstructions:
    """Tests for validate_instructions_against_tools()."""

    def test_passes_when_all_tools_documented(self) -> None:
        """Should return no missing tools when instructions mention all tool names."""
        mcp = _make_server_with_tool()
        instructions = "Use example_tool to do things."
        missing = validate_instructions_against_tools(instructions, mcp)
        assert missing == []

    def test_fails_when_tool_missing_from_instructions(self) -> None:
        """Should return the tool name when it's not mentioned in instructions."""
        mcp = _make_server_with_tool()
        instructions = "This server has no tools documented."
        missing = validate_instructions_against_tools(instructions, mcp)
        assert "example_tool" in missing

    def test_ignores_builtin_mcp_tools(self) -> None:
        """Should not flag internal/builtin MCP tools that don't need documentation."""
        mcp = FastMCP("test-server")
        instructions = "Empty server."
        missing = validate_instructions_against_tools(instructions, mcp)
        assert missing == []


# ──────────────────────────────────────────────
# generate_tool_documentation
# ──────────────────────────────────────────────


class TestGenerateToolDocumentation:
    """Tests for generate_tool_documentation()."""

    def test_generates_markdown_with_tool_name(self) -> None:
        """Should produce markdown containing the tool name."""
        mcp = _make_server_with_tool()
        docs = generate_tool_documentation(mcp)
        assert "example_tool" in docs

    def test_generates_markdown_with_docstring(self) -> None:
        """Should include the tool's docstring in the output."""
        mcp = _make_server_with_tool()
        docs = generate_tool_documentation(mcp)
        assert "example tool for testing" in docs.lower()

    def test_empty_server_returns_header_only(self) -> None:
        """Should return a header even when no tools are registered."""
        mcp = FastMCP("test-server")
        docs = generate_tool_documentation(mcp)
        assert isinstance(docs, str)
        assert len(docs) > 0
