# Spec 21: Priority Modifiers

## Overview

Add context-aware priority modifiers that adjust the base score by +/-0.5, and lower the NOW tier threshold from 4.0 to 3.5 to match the product direction paper.

## User Stories

1. **As an auditor**, I want findings associated with recently changed code that has no test coverage to be automatically boosted in priority, so that the most dangerous gaps surface first.
   - AC: A finding linked to a file in the current diff with zero coverage gets +0.5 added to its base score.

2. **As an auditor**, I want findings associated with flaky or quarantined tests to be boosted, so that instability in critical paths is prioritized.
   - AC: A finding tagged with flakiness or linked to a quarantined test gets +0.5.

3. **As an auditor**, I want findings in areas where CI has no debugging artifact to be boosted, so that blind spots in observability are surfaced.
   - AC: A finding where no CI artifact covers the affected path gets +0.5.

4. **As an auditor**, I want findings on auto-generated low-risk code to be deprioritized, so that noise is reduced.
   - AC: A finding on auto-generated code with risk <= 2 gets -0.5.

5. **As an auditor**, I want findings requiring architecture work outside the audit scope to be deprioritized, so that actionable items rank higher.
   - AC: A finding marked as requiring out-of-scope architecture work gets -0.5.

6. **As an auditor**, I want the NOW tier to trigger at score >= 3.5 instead of 4.0, so that more critical findings get immediate attention.
   - AC: `TIER_NOW_THRESHOLD` changes from 4.0 to 3.5.

## Non-Functional Requirements

- Modifiers are additive and stack (a finding can get multiple +0.5 modifiers).
- Final score is clamped to [1.0, 5.0] after modifiers are applied.
- Modifiers are visible in the finding's serialized output (new `modifiers_applied` field).
- Backward compatible: existing findings without modifier context score identically to before (no modifiers applied if context is absent).

## Migration Notes

- This is a **breaking behavioral change**: findings previously classified as NEXT (score 3.5-3.99) will now be classified as NOW.
- Requires minor version bump (0.x.0 → 0.x+1.0).
- CHANGELOG must document the threshold change prominently.

## Out of Scope

- Automatic git diff detection (the LLM provides diff context via tool calls).
- Custom user-defined modifiers beyond the five defined here.
