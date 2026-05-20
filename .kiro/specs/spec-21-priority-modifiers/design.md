# Spec 21: Priority Modifiers - Design

## Architecture

Modifiers live in `scoring_engine.py` alongside the existing weight-based formula. They are applied after the base score is computed.

```
base_score = weighted_sum(risk, usage, complexity, testability, roi)
modified_score = clamp(base_score + sum(applicable_modifiers), 1.0, 5.0)
```

## Data Model Changes

### Finding model (finding_models.py)

Add field:
```python
modifiers_applied: list[str] = Field(
    default_factory=list,
    description="List of modifier codes applied to this finding (e.g., 'CHANGED_NO_COV', 'FLAKY')"
)
```

### Modifier enum (scoring_engine.py)

```python
PRIORITY_MODIFIERS: dict[str, float] = {
    "CHANGED_NO_COV": +0.5,   # Changed code with no test coverage
    "FLAKY_CRITICAL": +0.5,   # Associated with flaky/quarantined test
    "NO_CI_ARTIFACT": +0.5,   # No CI artifact for debugging this area
    "AUTO_GENERATED": -0.5,   # Auto-generated, low-risk code
    "OUT_OF_SCOPE_ARCH": -0.5, # Requires architecture work outside audit scope
}
```

## Threshold Change

```python
TIER_NOW_THRESHOLD: float = 3.5   # was 4.0
TIER_NEXT_THRESHOLD: float = 2.5  # unchanged
```

## Tool Changes

### `score_all_findings` (existing tool)

After computing base score, iterate through modifier conditions:
- Check finding metadata/tags for modifier applicability.
- Apply matching modifiers, record in `modifiers_applied`.
- Clamp final score.

### New tool: `add_modifier_to_finding`

```python
async def add_modifier_to_finding(
    ctx: Context,
    finding_id: str,
    modifier: str,  # Must be a key in PRIORITY_MODIFIERS
) -> str:
```

Allows the LLM to tag a finding with a modifier before scoring. This is the primary mechanism - the LLM determines applicability based on its analysis of the codebase context.

### New tool: `remove_modifier_from_finding`

```python
async def remove_modifier_from_finding(
    ctx: Context,
    finding_id: str,
    modifier: str,  # Must be a key in PRIORITY_MODIFIERS
) -> str:
```

Allows the LLM to correct a mistakenly applied modifier.

### New tool: `list_priority_modifiers`

Returns the available modifiers and their values for LLM reference.

## Scoring Flow

```
1. LLM analyzes findings in context (diff, CI config, code patterns)
2. LLM calls add_modifier_to_finding for applicable findings
3. LLM calls score_all_findings
4. Engine computes base_score + sum(modifiers), clamps, assigns tier
```
