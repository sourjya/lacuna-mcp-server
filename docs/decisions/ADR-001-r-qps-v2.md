# ADR-001: R-QPS v2 - Trust pillar, impact x likelihood ranking, drafted impact

| Field | Value |
|-------|-------|
| **Status** | Accepted. Decisions 1 and 2 accepted by Joe (2026-12-30); decision 3 (the impact file design) accepted by Joe (2026-12-30) |
| **Date** | 2026-12-30 |
| **Decision Makers** | Joe (owner) |
| **Ticket** | LCN-10 (closes LCN-9 item 13 at step 4) |
| **Research** | [r-qps-v2.md](../research/r-qps-v2.md), [evidence README](../research/evidence-README.md) |

## Context

v1 R-QPS put four tags on every finding. Only Risk was ever set. Quadrant,
Pyramid and Size were empty on every finding, and four of the five scoring
inputs were always 1. On six public repos all 764 findings landed in LATER.
A backtest gave the v1 signal an Area Under the ROC Curve (AUC) of 0.46
(a coin flip is 0.50; 1.0 is perfect ranking). The research pack has the
numbers.

## Decision Drivers

- Rank findings so the ones that matter come first, and prove it with a backtest.
- Stop printing tags that carry no information.
- Name the question the best checks — LG-01 (a piped command hides its exit code) and LG-02 (a failure is swallowed by `|| true` or similar) — already ask: would a failure be seen?
- No setup step people must do by hand: they will not do it.

## Considered Options

1. **Keep v1, fill in the tags** - Quadrant and Pyramid describe a suite, not a
   finding, so per-finding values would still say nothing.
2. **Tune the v1 weights** - the weighted sum lets an easy, unimportant gap
   outrank a hard, important one. Tuning keeps that flaw.
3. **R-QPS v2** - the model in the research pack. Chosen.

## Decision

### 1. Add Trust as a fifth pillar (accepted)

Pillars are R (Risk), Q (Quadrant), P (Pyramid), S (Size) and T (Trust:
"if a test failed, would anyone find out?"). Each rule in
`lacuna_mcp_server/rules/registry.json` lists its pillars. Each finding
carries one `pillars` list copied from its rule. The v1 `rqps` object
(`risk`, `quadrant`, `pyramid_level`, `size`) is removed.

**How each pillar is measured:**

| Pillar | Question it asks | How Lacuna measures it |
|--------|-----------------|----------------------|
| **Risk** | Is important code untested? | Counts source files with no matching test, and changed lines with no coverage. Per-finding. |
| **Quadrant** | What kinds of tests exist? | Classifies test files as unit, integration or e2e by path and import patterns. One line per repo, not per finding. |
| **Pyramid** | Is the test mix healthy? | Counts test files at each level and compares to the ideal ratio (many unit, fewer integration, few e2e). One line per repo, not per finding. |
| **Size** | How big is the untested surface? | Lines of code in the file the finding points to. Per-finding. |
| **Trust** | If a test failed, would anyone find out? | Checks for swallowed exit codes (`LG-01`: piped commands hide failures; `LG-02`: `\|\| true` discards them), no-assertion tests, silent skips, missing coverage reporting, and missing CI artifacts. Per-finding. Trust is new in v2 — it was added because LG-01 and LG-02, the two most actionable checks in v1, both ask the same underlying question: can the safety net actually catch anything? |

Quadrant and Pyramid become one suite-level line each per repo (step 7), not
per-finding tags.

### 2. Rank by impact x likelihood, no compatibility mode (accepted)

- Impact 1 to 5, likelihood 1 to 5, exposure = impact x likelihood.
- Likelihood: the average of the file's rank for commits in the 12 months
  before the HEAD commit date and for branch count, in five equal bands; +1
  (max 5) if changed lines have no covering test. Shallow clone: branch count
  alone, said in the finding.
- Tiers: NOW (exposure 15+, or a blocking Trust finding), NEXT (8 to 14, or
  impact 5), LATER (the rest), CHECK (would be NOW or NEXT but confidence is
  low).
- Effort orders work inside a tier only.
- The weighted score, its weights, its modifiers and their six tools are
  deleted (LCN-15). Findings from every store are scored (gap, CI, local gate), which
  closes LCN-9 item 13.

### 3. Impact is drafted, then confirmed by guided questions (accepted)

`.lacuna/impact.json` tells Lacuna how much each area of the codebase
matters. The scan reads it to set the **impact** side of the impact ×
likelihood score: a file in a high-impact area (payments, auth) ranks higher
than one in a low-impact area (docs, dev tooling). Without the file every
area gets a draft score from code heuristics, and findings are marked
"impact assumed."

Nobody writes this file by hand. `lacuna impact draft` proposes a
level per area from what the code does. `lacuna impact init` asks at most six
questions ("If this broke on a Friday night, what is the worst that happens?")
and two open ones, through the terminal or the MCP tools `impact_questions`
and `record_impact_answer`. Without the file the scan uses the draft and marks
findings "impact assumed". Guards: an agent may ask but never answer; "not
sure" keeps the draft; lowering a level-5 area needs a reason; the longer path
wins. Full design: [r-qps-v2.md, Setting impact](../research/r-qps-v2.md#setting-impact-without-a-blank-form).

## Schema

`findings.json` `schema_version` goes from 1.0 to 2.0 (`scan.SCHEMA_VERSION`).
2.0 replaces `rqps` with `pillars`. Step 4 added `impact`, `likelihood`,
`exposure`, `tier`, `impact_assumed` and `rank_notes` to the same version.
`.lacuna/impact.json` is a separate document with its own
`schema_version: "1.0"`.

**Built (steps 3-6):** `lacuna_mcp_server/impact/` (draft, store, guided,
upkeep) and `lacuna_mcp_server/tools/ranking.py`. The v1 weighted scorer and
its six tools are deleted (LCN-15); plans, exports, the full audit and the
summary use the v2 tier. The "everything is critical" tie-break question is
built for the terminal flow (LCN-17), not yet in the MCP tools.

Readers in Kiro Rails: the `test-quality-hint` hook reads the `--format hints`
text, not the JSON, so it is unaffected. `/review-test-quality` reads
findings by fingerprint; it gains one line about `pillars`. Kiro Rails is a
separate repo, so the change ships as
`docs/fleet-updates/kiro-rails-review-test-quality-schema-2.patch` plus a
ticket.

## Build order

Each step works without the next.

1. This ADR, schema 2.0, the Kiro Rails patch.
2. `pillars` on every finding from the registry.
3. `lacuna impact draft` (from `docs/research/evidence/impact_draft.py`). Needs decision 3.
4. The new ranking, every store scored. Needs step 3 for impact.
5. `lacuna impact init` and its two MCP tools. Needs decision 3.
6. Upkeep: report new high-impact areas and stale paths.
7. Suite-level Quadrant and Pyramid lines (stderr, after the coverage line).
8. New checks: `changed-untested` (built as rule `lacuna-changed-untested`, the prefix every code rule uses), then `pseudo-tested` (built as rule `lacuna-pseudo-tested`, an opt-in `lacuna pseudo-test` command, LCN-14).

## Consequences

### Positive

- Every per-finding field carries information.
- Ranking can be checked against later bug fixes (target AUC 0.70+).
- No hand-written config is needed for useful ranking.

### Negative

- Breaking change to `findings.json`: `rqps` is gone. Few users today, so no
  compatibility mode.
- Likelihood needs git history; shallow clones get a weaker signal.

### Risks

- The impact draft is rough (it reads JavaScript only by imports). A person
  confirms it, and the scan says "impact assumed" until then.
- Cut-offs 15 and 8 are starting values; tune them with `evidence/backtest.py`.
