"""Integration tests for v0.3.x tools.

Tests new tools through FastMCP's call_tool interface to verify
registration, argument validation, and response serialization.
"""

from lacuna_mcp_server.server import mcp


class TestNewToolRegistration:
    """Verify all new v0.3.x tools are registered."""

    async def test_has_modifier_tools(self) -> None:
        """Priority modifier tools should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        assert "add_modifier_to_finding" in tools
        assert "remove_modifier_from_finding" in tools
        assert "list_priority_modifiers" in tools

    async def test_has_per_test_coverage_tools(self) -> None:
        """Per-test coverage tools should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        assert "ingest_per_test_coverage" in tools
        assert "get_tests_covering_file" in tools
        assert "list_incidentally_covered_files" in tools
        assert "get_per_test_coverage_instructions" in tools

    async def test_has_ci_linter_tool(self) -> None:
        """CI linter tool should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        assert "lint_ci_config" in tools

    async def test_has_ast_tools(self) -> None:
        """AST analysis tools should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        assert "classify_test_by_ast" in tools
        assert "build_ast_test_map" in tools
        assert "detect_test_anti_patterns" in tools
        assert "run_semgrep_rules" in tools

    async def test_has_guidance_tools(self) -> None:
        """Guidance tools should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        assert "get_mutation_testing_commands" in tools
        assert "get_benchmark_commands" in tools
        assert "get_fuzz_testing_commands" in tools
        assert "get_flakiness_fix_guidance" in tools

    async def test_has_trend_tools(self) -> None:
        """Trend tracking tools should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        assert "load_run_history" in tools
        assert "get_trend_report" in tools

    async def test_total_tool_count(self) -> None:
        """Should have 76 tools registered."""
        tools = mcp._tool_manager._tools
        assert len(tools) >= 76


class TestNewToolCalls:
    """Test calling new tools through FastMCP dispatch."""

    async def test_list_priority_modifiers(self) -> None:
        """Should return modifier table."""
        result = await mcp.call_tool("list_priority_modifiers", {})
        text = result[0][0].text
        assert "CHANGED_NO_COV" in text
        assert "+0.5" in text or "0.5" in text

    async def test_get_per_test_coverage_instructions(self) -> None:
        """Should return language-specific instructions."""
        result = await mcp.call_tool("get_per_test_coverage_instructions", {})
        text = result[0][0].text
        assert "dynamic_context" in text

    async def test_lint_ci_config_unsupported(self) -> None:
        """Should return error for unsupported CI system."""
        result = await mcp.call_tool("lint_ci_config", {"ci_system": "jenkins"})
        text = result[0][0].text
        assert "unsupported" in text.lower()

    async def test_get_mutation_testing_commands_no_context(self) -> None:
        """Should indicate no languages when context not set."""
        await mcp.call_tool("clear_project_context", {})
        result = await mcp.call_tool("get_mutation_testing_commands", {})
        text = result[0][0].text
        assert "no language" in text.lower() or "set project context" in text.lower()

    async def test_get_mutation_testing_commands_with_context(self) -> None:
        """Should return mutmut commands for Python."""
        await mcp.call_tool("set_project_context", {
            "description": "Test",
            "languages": ["Python"],
        })
        result = await mcp.call_tool("get_mutation_testing_commands", {})
        text = result[0][0].text
        assert "mutmut" in text
        await mcp.call_tool("clear_project_context", {})

    async def test_get_flakiness_fix_guidance_all(self) -> None:
        """Should return all categories when no category specified."""
        result = await mcp.call_tool("get_flakiness_fix_guidance", {})
        text = result[0][0].text
        assert "timing" in text.lower()
        assert "concurrency" in text.lower()

    async def test_get_trend_report_no_history(self) -> None:
        """Should indicate no history when none loaded."""
        result = await mcp.call_tool("get_trend_report", {})
        text = result[0][0].text
        assert "no" in text.lower() and "history" in text.lower()

    async def test_classify_test_by_ast_missing_file(self) -> None:
        """Should handle missing file gracefully."""
        result = await mcp.call_tool("classify_test_by_ast", {"file_path": "/nonexistent.py"})
        text = result[0][0].text
        assert "error" in text.lower() or "not found" in text.lower()
