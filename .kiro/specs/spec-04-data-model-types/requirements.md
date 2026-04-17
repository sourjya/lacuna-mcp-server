# spec-04-data-model-types: Requirements

## User Stories

1. **US-01**: As an LLM agent, I can list all available data models so that I know which models have enum types to query.
   - AC: `list_data_models` returns model names with descriptions
   - AC: Includes all models from project_models and future inventory/finding models

2. **US-02**: As an LLM agent, I can get the valid enum values for any model so that I pass correct values to set/add tools.
   - AC: `get_data_model_types` accepts a model name and returns its enum values
   - AC: Returns human-readable descriptions alongside values
   - AC: Returns clear error for unknown model names

## Non-Functional Requirements

- NFR-01: Adding a new enum to any models/ file should require only a registry entry, not code changes in data_model_types.py
- NFR-02: Response size < 10KB per call

## Out of Scope

- Modifying enum values via tools (enums are code-defined constants)
- Validating user input against enums (that's the tool's job)
