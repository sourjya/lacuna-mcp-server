"""Integration tests for the Lacuna MCP server.

Tests the full MCP server by calling tools through FastMCP's internal
call_tool method, which exercises the full tool registration, argument
validation, and response serialization pipeline without needing a
transport layer.

The in-memory transport (create_connected_server_and_client_session)
has teardown issues with pytest-asyncio's cancel scope handling, so
we test at the FastMCP layer instead - this still validates that all
tools are properly registered and callable end-to-end.
"""


from lacuna_mcp_server.server import mcp

# ──────────────────────────────────────────────
# Server lifecycle
# ──────────────────────────────────────────────


class TestServerLifecycle:
    """Tests that the server has all tools registered and callable."""

    async def test_server_lists_all_tools(self) -> None:
        """Server should have all 57+ tools registered."""
        tools = mcp._tool_manager._tools
        assert len(tools) >= 57

    async def test_has_core_tools(self) -> None:
        """Key tools from each phase should be registered."""
        tools = set(mcp._tool_manager._tools.keys())
        expected = [
            "get_test_gap_audit_plan",
            "set_project_context",
            "run_inventory_scan",
            "ingest_coverage_report",
            "detect_gaps",
            "score_all_findings",
            "export_audit_report",
            "suggest_test_skeleton",
            "compare_runs",
        ]
        for name in expected:
            assert name in tools, f"Missing tool: {name}"


# ──────────────────────────────────────────────
# Tool calls through FastMCP
# ──────────────────────────────────────────────


class TestToolCalls:
    """Tests that call tools through FastMCP's internal dispatch."""

    async def test_get_audit_plan(self) -> None:
        """Should return the full audit plan markdown."""
        result = await mcp.call_tool("get_test_gap_audit_plan", {"directory": "."})
        text = result[0][0].text
        assert "Phase 1" in text
        assert "Phase 8" in text

    async def test_set_and_get_project_context(self) -> None:
        """Should set context and retrieve it back."""
        await mcp.call_tool("set_project_context", {
            "description": "Integration test project",
            "languages": ["Python"],
            "test_runners": ["pytest"],
        })
        result = await mcp.call_tool("get_project_context", {})
        text = result[0][0].text
        assert "Integration test project" in text
        assert "Python" in text
        await mcp.call_tool("clear_project_context", {})

    async def test_validate_incomplete_context(self) -> None:
        """Should report incomplete context when fields are missing."""
        await mcp.call_tool("clear_project_context", {})
        result = await mcp.call_tool("validate_project_context_completeness", {})
        text = result[0][0].text
        assert "missing" in text.lower() or "incomplete" in text.lower()

    async def test_list_data_models(self) -> None:
        """Should return available data models."""
        result = await mcp.call_tool("list_data_models", {})
        text = result[0][0].text
        assert "Language" in text
        assert "GapType" in text

    async def test_get_data_model_types(self) -> None:
        """Should return enum values for a model."""
        result = await mcp.call_tool("get_data_model_types", {"model_name": "AuditMode"})
        text = result[0][0].text
        assert "review" in text
        assert "apply" in text

    async def test_get_audit_progress(self) -> None:
        """Should return phase progress report."""
        result = await mcp.call_tool("get_audit_progress", {})
        text = result[0][0].text
        assert "Phase" in text

    async def test_add_and_list_findings(self) -> None:
        """Should add a finding and list it back."""
        await mcp.call_tool("clear_findings", {})
        await mcp.call_tool("add_finding", {
            "category": "unit",
            "title": "Integration test finding",
            "summary": "Created during integration test",
            "gap_type": "missing",
            "risk": 3,
        })
        result = await mcp.call_tool("list_findings", {})
        text = result[0][0].text
        assert "Integration test finding" in text
        await mcp.call_tool("clear_findings", {})

    async def test_agent_added_finding_is_source_model(self) -> None:
        """LCN-9 item 15: a finding added through the MCP tool is `source: model`.

        The scan contract says agent findings are `model` and never block;
        detector findings stay `tool`.
        """
        from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings

        await mcp.call_tool("clear_findings", {})
        await mcp.call_tool("add_finding", {
            "category": "unit", "title": "Agent gap", "summary": "s", "gap_type": "missing", "risk": 4,
        })
        _add_finding("unit", "Detector gap", "s", "missing")
        by_title = {f.title: f for f in _findings.values()}
        assert by_title["Agent gap"].source == "model"
        assert by_title["Detector gap"].source == "tool"
        await mcp.call_tool("clear_findings", {})

    async def test_score_findings(self) -> None:
        """Should score findings and return sorted results."""
        await mcp.call_tool("clear_findings", {})
        await mcp.call_tool("add_finding", {
            "category": "unit",
            "title": "High risk gap",
            "summary": "s",
            "gap_type": "missing",
            "risk": 5,
        })
        result = await mcp.call_tool("score_all_findings", {})
        text = result[0][0].text
        assert "High risk gap" in text
        await mcp.call_tool("clear_findings", {})

    async def test_full_mini_workflow(self) -> None:
        """End-to-end mini workflow: context -> inventory -> detect -> score."""
        # Phase 1
        await mcp.call_tool("set_project_context", {
            "description": "E2E test",
            "languages": ["Python"],
            "test_runners": ["pytest"],
        })

        # Phase 2
        await mcp.call_tool("clear_inventory", {})
        await mcp.call_tool("add_source_entry", {
            "file_path": "src/app.py",
            "language": "Python",
            "line_count": 100,
        })
        await mcp.call_tool("add_test_entry", {
            "file_path": "tests/test_app.py",
            "test_name": "test_app",
            "level": "unit",
            "size": "small",
        })

        # Phase 5
        await mcp.call_tool("clear_findings", {})
        result = await mcp.call_tool("detect_gaps", {})
        text = result[0][0].text
        assert "Detection" in text or "finding" in text.lower()

        # Phase 8
        await mcp.call_tool("score_all_findings", {})

        # Progress
        result = await mcp.call_tool("get_audit_progress", {})
        assert isinstance(result[0][0].text, str)

        # Clean up
        await mcp.call_tool("clear_project_context", {})
        await mcp.call_tool("clear_inventory", {})
        await mcp.call_tool("clear_findings", {})
