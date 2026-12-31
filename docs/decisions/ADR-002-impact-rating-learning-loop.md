# ADR-002: Impact rating and learning loop - files, rules as data, no database in the scan, confirmed labels

| Field | Value |
|-------|-------|
| **Status** | Proposed. Written by the builder before phase 0, as spec section 8 asks; awaiting Joe's acceptance |
| **Date** | 2026-12-31 |
| **Decision Makers** | Joe (owner) |
| **Ticket** | LCN-18 (phase 0) |
| **Spec** | [impact-rating-learning-loop-spec.md](../research/impact-rating-learning-loop-spec.md), copied to [.kiro/specs/spec-26-impact-rating-learning-loop](../../.kiro/specs/spec-26-impact-rating-learning-loop/design.md) |
| **Builds on** | [ADR-001](ADR-001-r-qps-v2.md) decision 3 (impact x likelihood; this ADR changes how impact is found, not how it is used) |

## Context

ADR-001 gave each area of a repo an impact level from 1 to 5. Measurements
on 9 web apps (spec section 2) found three problems:

- Folder ratings are too coarse. In 6 of 9 apps the areas rated 5 held over
  half of all commit activity (E1), so "level 5" stopped meaning anything.
- Rules mined automatically from fix history did not hold up on other apps
  (median lift 0, E4).
- Labels proposed by an agent were wrong half the time in a hand-run round
  (2 of 4, E5), and a rule built from a wrong label matched in 4 apps.

## Decision Drivers

- The rating must point at code where fixes land more often than average,
  and that must be measurable (spec gates A2, A3).
- The same commit must give the same result on any machine (gate A4).
- No scan ever calls a model.
- A correction made once is never asked again.

## Decision

Four choices, taken together.

1. **Rate files, not folders.** Each source file gets its own level from
   facts read in its code. Areas only group files on the review screen
   (spec 4.2). Reason: E1.
2. **Rules are data.** A rule is a record in a fixed form that maps facts
   to a level (spec 4.3). No rule is code, and no rule is mined from history
   automatically. History only scores rules and fills the review queue
   (spec 4.6). Reason: E4, and a data rule can be checked, diffed and
   exported.
3. **A scan never reads the database.** The scan reads source files and the
   two `.lacuna` files only. The local database (spec 4.8) feeds the learning
   loop; what it learns reaches a scan only after it is written to
   `.lacuna/learned-rules.json`. The scan must not import `db`, `learn`,
   `history` or `review` (spec 4.10). Reason: gate A4.
4. **An agent proposes, a second call challenges, a person confirms.** No
   label becomes a rule until a separate call has tried to refute it and a
   person has confirmed it (spec 4.7). Reason: E5.

## Considered Options

1. **Keep folder ratings and tune them** - rejected: E1 shows the unit
   itself is too coarse.
2. **Mine rules from fix history** - rejected: E4.
3. **Let the scan read learned rules from the database** - rejected: two
   machines with different databases would rate the same commit differently.
4. **Trust agent labels directly** - rejected: E5.

## Consequences

### Positive

- Ratings can be judged by one tool, the history scorer, before any rule
  ships (phase 0 builds it first).
- Results are reproducible from the repo alone.
- Learned rules are plain records that a person can read and a pull request
  can promote (spec 6.2, A7).

### Negative

- Every label costs a person's confirmation. Learning is slower.
- Only Python is rated; other languages are counted as "not read".

### Risks

- The rules may carry little signal. Stop rule S1 (spec 8) ends the work
  after phase 1 if the median lift of level 5 files is below 1.0.

## Links

- Spec delivery plan: section 8
- Ticket: LCN-18
