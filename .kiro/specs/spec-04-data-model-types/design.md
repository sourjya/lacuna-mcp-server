# spec-04-data-model-types: Design

## Architecture

```
lacuna_mcp_server/
└── tools/
    └── data_model_types.py    # Registry + 2 MCP tools
```

## Design

A registry dict maps model names to their enum classes. The two tools query this registry.

```python
_MODEL_REGISTRY: dict[str, type[Enum]] = {
    "Language": Language,
    "TestRunner": TestRunner,
    "CISystem": CISystem,
    "AuditMode": AuditMode,
}
```

New enums from future specs (TestLevel, TestSize, GapType, etc.) are added to the registry as they're built.

## Tools

| Tool | Args | Returns |
|------|------|---------|
| `list_data_models` | None | Markdown list of model names + descriptions |
| `get_data_model_types` | `model_name: str` | Markdown list of enum values for that model |
