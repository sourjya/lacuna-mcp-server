# spec-03-step-orchestrator: Requirements

## User Stories

1. **US-01**: As a developer, I can get guidance for any audit phase so that the LLM knows exactly what tools to use and what outputs to produce.
   - AC: `get_phase_N_guidance` returns markdown with objective, steps, tools, expected outputs
   - AC: One guidance tool per phase (1-8)

2. **US-02**: As a developer, I can check current phase status and completion so that I know where I am in the audit.
   - AC: `get_current_phase_status` returns phase number, name, completion percentages
   - AC: Completion auto-detected from global state (not manual marking)

3. **US-03**: As a developer, I can advance to the next phase so that the audit progresses in order.
   - AC: `advance_phase` marks current phase complete and returns next phase guidance
   - AC: Cannot skip phases (sequential enforcement)

4. **US-04**: As a developer, I can get overall audit progress so that I can see a summary of all phases.
   - AC: `get_audit_progress` returns markdown with all phases, status icons, completion %

## Non-Functional Requirements

- NFR-01: Phase completion detection must not import tool modules at module level (lazy imports only)
- NFR-02: Phase guidance text must be self-contained (no external references needed)

## Out of Scope

- `execute_full_audit` (deferred to spec-17)
- Phase-specific tool implementations (each phase has its own spec)
