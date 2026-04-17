"""Enum lookup tools for all data models.

Provides a registry of all enum types used across the server so the LLM
can discover valid values when calling tools like set_project_context.
New enums from future specs are added to _MODEL_REGISTRY as they're built.

See also: models/project_models.py for the current enum definitions.
"""

from enum import Enum

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.models.finding_models import Confidence, FindingCategory, GapType
from lacuna_mcp_server.models.inventory_models import TestLevel, TestSize
from lacuna_mcp_server.models.project_models import (
    AuditMode,
    CISystem,
    Language,
    TestRunner,
)

# ──────────────────────────────────────────────
# Registry - maps model names to enum classes
# Add new enums here as they're built in future specs.
# ──────────────────────────────────────────────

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

    Returns:
        Markdown-formatted list of model names.
    """
    lines = ["# Available Data Models", ""]
    for name, enum_cls in _MODEL_REGISTRY.items():
        lines.append(f"- **{name}** ({len(enum_cls)} values)")
    return "\n".join(lines)


def _get_data_model_types(model_name: str) -> str:
    """Get the valid enum values for a specific model.

    Args:
        model_name: Case-sensitive model name (e.g. "Language").

    Returns:
        Markdown list of values, or error for unknown models.
    """
    enum_cls = _MODEL_REGISTRY.get(model_name)
    if enum_cls is None:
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
    """Register data model type lookup tools.

    Args:
        mcp: The FastMCP server instance.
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
