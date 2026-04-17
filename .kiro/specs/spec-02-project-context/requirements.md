# spec-02-project-context: Requirements

## User Stories

1. **US-01**: As a developer, I can set the project context (description, languages, test runners, CI, scope) in one call so that the audit knows what it's working with.
   - AC: `set_project_context` accepts all fields
   - AC: Validates enum values for languages, test runners, CI systems
   - AC: Returns confirmation with field count

2. **US-02**: As a developer, I can auto-detect the project stack from repo files so that I don't have to manually specify languages and frameworks.
   - AC: `detect_project_stack` reads pyproject.toml, package.json, Cargo.toml, go.mod, pom.xml, etc.
   - AC: Detects test runners from config files (pytest.ini, jest.config, vitest.config, etc.)
   - AC: Detects CI system from .github/workflows/, .gitlab-ci.yml, Jenkinsfile, etc.
   - AC: Returns detected stack without modifying context (user confirms)

3. **US-03**: As a developer, I can validate that project context is complete before proceeding to Phase 2 so that the audit has sufficient information.
   - AC: `validate_project_context_completeness` checks required fields
   - AC: Returns clear message about what's missing

4. **US-04**: As a developer, I can get/clear the project context so that I can review or reset the audit scope.
   - AC: `get_project_context` returns current state
   - AC: `clear_project_context` resets to defaults

## Non-Functional Requirements

- NFR-01: Stack detection completes in < 5 seconds for repos up to 10K files
- NFR-02: All enum values have human-readable descriptions

## Out of Scope

- Parsing source code content (that's the LLM's job)
- Running external tools (detection is file-presence only)
