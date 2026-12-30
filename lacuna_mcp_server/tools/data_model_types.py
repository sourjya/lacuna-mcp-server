"""Enum lookup tools for all data models.

This module provides a central registry of all enum types used across the
Lacuna MCP server, allowing the LLM to discover valid values at runtime
when calling tools that accept enum parameters (e.g. set_project_context
expects Language, TestRunner, CISystem values).

Architecture role: This is a meta-tool - it doesn't perform analysis but
supports the LLM's ability to use other tools correctly. Without it, the
LLM would have to guess valid enum values or the tool descriptions would
need to enumerate every possible value (which becomes stale as enums grow).
It is referenced in the audit plan (audit_plan.py) under "Navigation Tools".

Key design decisions:
- Single _MODEL_REGISTRY dict rather than auto-discovery via introspection.
  This is intentional: explicit registration prevents accidental exposure of
  internal enums that aren't meant for LLM consumption, and makes it obvious
  which enums are part of the public tool interface.
- New enums from future specs are added to _MODEL_REGISTRY manually. This is
  a small maintenance cost but keeps the registry auditable and predictable.
- Returns markdown strings (not structured data) because the LLM consumer
  reads natural language better than JSON for discovery-style queries.

See also: models/project_models.py for Language, TestRunner, CISystem, AuditMode
See also: models/inventory_models.py for TestLevel, TestSize
See also: models/finding_models.py for GapType, FindingCategory, Confidence
"""

from enum import Enum

from lacuna_mcp_server.models.finding_models import Confidence, FindingCategory, GapType
from lacuna_mcp_server.models.inventory_models import TestLevel, TestSize
from lacuna_mcp_server.models.project_models import (
    AuditMode,
    CISystem,
    Language,
    TestRunner,
)
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Registry - maps model names to enum classes
# ──────────────────────────────────────────────

# Central registry of all enum types exposed to the LLM via tools.
# Keys are the human-readable model names used in tool parameters and
# documentation. Values are the actual Python Enum classes.
# Add new enums here as they are built in future specs - do NOT use
# auto-discovery, as not all enums should be exposed to the LLM.
_MODEL_REGISTRY: dict[str, type[Enum]] = {
    "Language": Language,
    "TestRunner": TestRunner,
    "CISystem": CISystem,
    "AuditMode": AuditMode,
    "TestLevel": TestLevel,
    "TestSize": TestSize,
    "GapType": GapType,
    "FindingCategory": FindingCategory,
    "Confidence": Confidence,
}


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _list_data_models() -> str:
    """List all registered data models with their enum member count.

    This is the discovery entry point - the LLM calls this first to see
    which models are available, then calls _get_data_model_types for the
    specific model it needs.

    Returns:
        Markdown-formatted bullet list of model names with value counts.
    """
    lines = ["# Available Data Models", ""]
    for name, enum_cls in _MODEL_REGISTRY.items():
        lines.append(f"- **{name}** ({len(enum_cls)} values)")
    return "\n".join(lines)


def _get_data_model_types(model_name: str) -> str:
    """Get the valid enum values for a specific model.

    Called by the LLM when it needs to know what values are accepted for
    a particular parameter (e.g. "what languages can I pass to
    set_project_context?").

    Args:
        model_name: Case-sensitive model name as it appears in
            _MODEL_REGISTRY (e.g. "Language", "GapType"). Must match
            exactly - no fuzzy matching is performed.

    Returns:
        Markdown list of enum member values for the requested model.
        If the model name is not found, returns an error message listing
        all available model names to help the LLM self-correct.
    """
    enum_cls = _MODEL_REGISTRY.get(model_name)
    if enum_cls is None:
        # Include available names in the error so the LLM can retry
        # without needing a separate list_data_models call.
        available = ", ".join(_MODEL_REGISTRY.keys())
        return f"Unknown model: '{model_name}'. Available: {available}"

    lines = [f"# {model_name} Values", ""]
    for member in enum_cls:
        lines.append(f"- `{member.value}`")
    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register data model type lookup tools with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules.
    Registers two tools: one for listing available models, one for
    querying a specific model's values.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers list_data_models and get_data_model_types tools on the server.
    """

    @mcp.tool()
    async def list_data_models(ctx: Context) -> str:
        """List all available data models that have enum types.

        Use this to discover which models you can query with get_data_model_types.
        """
        return _list_data_models()

    @mcp.tool()
    async def get_data_model_types(ctx: Context, model_name: str) -> str:
        """Get the valid enum values for a data model.

        Pass the model name (e.g. "Language", "AuditMode") to see all
        accepted values for that type. Use list_data_models to see available models.
        """
        return _get_data_model_types(model_name)
