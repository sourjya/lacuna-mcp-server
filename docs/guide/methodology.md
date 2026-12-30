# Detection methodology

[Back to the README](../../README.md) · [Guide index](README.md) · [Rules reference](rules.md)

This page explains **why** Lacuna sorts testing problems the way it does.
[Detection rules](rules.md) is the quick reference; this page is the reasoning
behind it.

Lacuna answers three questions about a test suite, in order:

1. **What kind of gap is this?** One of six gap types.
2. **Does a local gate hide failures?** Rules LG-01 to LG-06.
3. **How much does it matter, and what do we fix first?** R-QPS tags and a
   priority score.

---

## 1. Six gap types

"Coverage is 62%" tells you almost nothing about what to do next. A gap type
names the *shape* of the problem, and each shape has a different fix. The six
types are defined by the `GapType` enum in
`lacuna_mcp_server/models/finding_models.py`.

| Gap type | The question it answers | Typical fix |
|----------|------------------------|-------------|
| `missing` | Is there a test at all? | Write one |
| `weak` | Does the test actually check anything? | Add assertions, cover branches |
| `redundant` | Are we paying twice for the same check? | Merge or delete tests |
| `brittle` | Can we trust the result? | Remove timing, order and shared state |
| `slow` | Is the test at the right level? | Move it down the pyramid |
| `misconfigured` | Does the gate even report failures? | Fix CI or local gate config |

### missing: no test exists

The simplest gap: code that no test touches.

> **Example** (rule `lacuna-unmapped-source`): `src/billing/refund.py` has no
> matching test file such as `tests/unit/test_refund.py`. Lacuna reports
> "No test for src/billing/refund.py". The rule `lacuna-no-benchmark` uses the
> same type for performance-sensitive code that has no benchmark.

### weak: a test exists, but proves little

A test that runs code without checking its result raises the coverage number
but catches almost nothing. This is the gap coverage percentages hide best.

> **Example** (rules `lacuna-low-coverage`, `lacuna-weak-branches`,
> `lacuna-incidental-coverage`, `lacuna-mutation-candidate`): a test for
> `auth.py` asserts `response.status_code == 200` and never looks at the body,
> so every `if` branch inside `auth.py` is executed but none is verified. Or
> `utils/dates.py` is only covered *incidentally*, by tests written for some
> other module.

### redundant: duplicate coverage

Five tests that all walk the same happy path cost five times the run time and
maintenance, and still leave the error paths untested.

> **Example:** `test_login_ok`, `test_login_success`, `test_valid_login` and
> two more all post the same valid credentials and check the same redirect.

No deterministic `lacuna scan` rule emits `redundant` today; it comes from the
model-assisted audit, where an assistant reads the tests and records the
finding with its evidence.

### brittle: the result cannot be trusted

A test that passes or fails depending on timing, order or the machine is worse
than no test: people learn to re-run it, then to ignore it.

> **Example** (rules `lacuna-flaky-test`, `lacuna-isolation-check`): a test
> calls `time.sleep(2)` and then asserts a background job finished, or two tests
> share a module-level list and only pass in file order.

### slow: unreasonably slow for its level

A "unit" test that opens a real database connection takes seconds instead of
milliseconds. Multiply by a few hundred and developers stop running the suite
before they push.

> **Example:** `tests/unit/test_orders.py` creates a Postgres schema per test.

Like `redundant`, `slow` is recorded by the model-assisted audit (often from
test timing data) rather than by a deterministic scan rule. The local gate rule
LG-05 catches one common cause, but files it as `misconfigured` because the
root cause is fixture setup.

### misconfigured: the gate itself is broken

The tests may be fine, but CI or the local gate cannot see when they fail.
This is the most dangerous type because everything *looks* green.

> **Example** (local gate rules LG-01 to LG-06, rule `lacuna-ci-lint`):
> `make test | tee test.log` returns the exit code of `tee`, not `pytest`, so a
> failing suite still passes the gate.

**Why exactly these six?** Each type maps to a different decision for the
person reading the report: *write*, *strengthen*, *delete*, *stabilise*,
*relocate*, or *reconfigure*. If two problems need the same fix, they share a
type; if they need different fixes, they get different types.

---

## 2. Local gate rules LG-01 to LG-06

Hosted CI files get audited by many tools. The gates developers run **on their
own machine** — Makefiles, shell scripts, git hooks, `.ci-config` files, test
fixtures, tsconfig files — usually get audited by none, yet they decide what
reaches CI. The rules live in `lacuna_mcp_server/tools/local_gate_auditor.py`.
Every local gate finding has gap type `misconfigured`.

| Rule | What it detects | Why it matters | Risk | Blocking |
|------|-----------------|----------------|:---:|:---:|
| LG-01 | A test or check command piped (`\|`) with no `pipefail` | The shell returns the *last* command's exit code, so `pytest \| tee log` hides failures | 4 | No (v1.0.1) |
| LG-02 | A lint, type-check or test command ending in `\|\| true` or sent to `/dev/null` | The failure is swallowed on purpose; the gate can never fail | 4 | No (v1.0.1) |
| LG-03 | A fixture calling `pytest.skip` inside an `except` around a connection | When the database is down, tests are *skipped*, not failed, and CI goes green without running them | 2 | No |
| LG-04 | A test-count baseline below 80% of the tests actually found | Up to a fifth of the suite could vanish without the count check noticing | 2 | No |
| LG-05 | A function-scoped fixture that creates or drops the whole schema | The suite becomes slow and order-dependent | 2 | No |
| LG-06 | An app-build tsconfig with no `strict` setting | Type errors that a strict compiler would stop can reach production | 2 | No |

**Why LG-01 and LG-02 are advisory for now.** In v1.0 these two rules blocked.
Their line matcher flagged quoted text and comments and missed `|| :` or
`; true`, so most of their blocking findings were false. v1.0.1 reads commands
token by token and makes both advisory until a full shell parser lands.

**Which rules may block.** A blocking finding fails `lacuna scan`
(exit code 1), so it must be both deterministic and unambiguous. In v1.0.1 no
rule blocks. LG-01 and LG-02 are the only candidates: a pipe without
`pipefail` or an `|| true` on a test command hides failures in every case, so
they will block again once a full shell parser makes their matches reliable.
LG-03 to LG-06 are real risks but can have legitimate exceptions (an optional
integration fixture, a deliberately lenient tsconfig), so they report without
failing the gate.

---

## 3. R-QPS tags and the priority score

### The problem: one severity number is not enough

Most tools give each finding a single severity: high, medium, low. That works
for security scanners, which have shared vocabularies such as CVSS and STRIDE.
Testing has no equivalent. A single number cannot say:

- how bad it is if this code breaks,
- what *kind* of test is missing,
- where in the test portfolio the fix belongs,
- and how expensive that test will be to run.

Two findings can both be "high" while one needs a 20-millisecond unit test and
the other a multi-minute end-to-end run against external services. A team
planning a sprint needs to know the difference.

### How R-QPS was derived

Instead of inventing a new scale, Lacuna combines four frameworks that testers
already use, each answering one of the questions above. (Sources are listed in
[Credits](credits.md).)

| Tag | Borrowed from | Question it answers | Values |
|-----|---------------|---------------------|--------|
| **R**isk | Risk-based testing (ISTQB) | How bad is a failure here? | 1 to 5 |
| **Q**uadrant | Agile Testing Quadrants (Marick; Crispin and Gregory) | What kind of test is missing? | Q1 to Q4 |
| **P**yramid | Test pyramid (Cohn) | At which level does the fix belong? | unit, integration, e2e |
| **S**ize | Google test sizes | How costly is the test to run? | small, medium, large |

The four are deliberately **independent**: knowing one tells you little about
the others. A risk-5 gap can need a small unit test (Q1, unit, small) or a large
security test (Q4, e2e, large). Keeping them separate lets a report answer
questions like "show me every risk-4+ gap that a small test would close" —
cheap, high-value work.

#### Risk (1 to 5): business impact

| Score | Meaning | Example |
|:---:|---------|---------|
| 1 | Cosmetic | A log message format |
| 2 | Internal tooling | A developer script |
| 3 | User-facing feature | A search filter |
| 4 | Auth, payments, public APIs | Session handling |
| 5 | Security, compliance, personal data | Password reset, PII export |

Risk comes first because risk-based testing's core idea is that test effort
should follow the cost of failure, not the line count.

#### Quadrant (Q1 to Q4): the kind of test

| Quadrant | Faces | Purpose | Typical tests |
|----------|-------|---------|---------------|
| Q1 | Technology | Supports development | Unit, component |
| Q2 | Business | Supports development | Functional, API |
| Q3 | Business | Critiques the product | Exploratory, acceptance |
| Q4 | Technology | Critiques the product | Performance, security |

A suite with hundreds of Q1 tests and nothing in Q4 has a blind spot that line
coverage cannot show.

#### Pyramid: the level of the fix

Many fast unit tests, fewer integration tests, few end-to-end tests. Tagging the
level tells you whether a fix keeps the portfolio balanced or tips it into an
"ice-cream cone" of slow, fragile e2e tests.

#### Size: the cost to run

| Size | Allowed | Time budget |
|------|---------|-------------|
| Small | No I/O, single process | Under 1 second |
| Medium | Localhost only (database, local services) | Under 30 seconds |
| Large | External systems | Minutes |

Size is about isolation, not lines of code. It is what turns "we should add a
test" into a realistic estimate of CI cost.

### How the tags are filled in

These fields live on every finding (`Finding.rqps` in
`lacuna_mcp_server/models/finding_models.py`):

- **Risk** is always set. Each deterministic rule assigns a fixed risk (for
  example LG-01 is 4, `lacuna-unmapped-source` is 2), and it is copied into both
  `finding.risk` and `finding.rqps.risk`.
- **Quadrant, Pyramid and Size** are classification tags filled in during the
  model-assisted audit, where the assistant has read the code and tests. The
  deterministic `lacuna scan` leaves them empty rather than guess.

### From tags to a priority score

The tags *describe* a gap. To *order* the work, Lacuna computes a
`priority_score` in `lacuna_mcp_server/tools/scoring_engine.py`. Risk is the
link between the two: it is both the R tag and the heaviest weight in the score.
Quadrant, Pyramid and Size are not inputs to the score; they are used to group
and filter findings, while the score decides order.

The score uses five dimensions, each an integer from 1 to 5:

| Dimension | Measures | Default weight |
|-----------|----------|:---:|
| Risk | Business impact if the code fails (the R tag) | 0.30 |
| Usage | How often the code runs or changes | 0.20 |
| ROI | Value of the test relative to the effort | 0.20 |
| Complexity | How intricate the code is | 0.15 |
| Testability | How easy the code is to test | 0.15 |

```
base  = 0.30 x risk + 0.20 x usage + 0.15 x complexity
      + 0.15 x testability + 0.20 x roi
final = clamp(base + modifiers, 1.0, 5.0)
```

The weights sum to 1.0, so the base score is always between 1.0 and 5.0, on the
same scale as each input. Weights can be changed with `set_scoring_weights`
(the server refuses weights that do not sum to 1.0).

**Modifiers** adjust the score by ±0.5 for context the formula cannot see:

| Modifier | Effect | When it applies |
|----------|:---:|-----------------|
| `CHANGED_NO_COV` | +0.5 | The code changed in the current diff and has no coverage |
| `FLAKY_CRITICAL` | +0.5 | A flaky or quarantined test is involved |
| `NO_CI_ARTIFACT` | +0.5 | No CI artifact exists to debug this area |
| `AUTO_GENERATED` | −0.5 | The code is generated and low-risk |
| `OUT_OF_SCOPE_ARCH` | −0.5 | The fix needs architecture work beyond the audit |

**Tiers** turn the score into a plan:

| Tier | Score | Meaning |
|------|:---:|---------|
| NOW | 3.5 or more | Fix this sprint |
| NEXT | 2.5 to 3.49 | Schedule next |
| LATER | under 2.5 | Backlog |

### Why a weighted score and not raw severity

- **Risk dominates but does not decide alone.** A risk-5 gap in code that never
  runs can rank below a risk-4 gap on the hottest path. Raw severity cannot
  express that; usage and ROI can.
- **Cost is part of priority.** Testability and ROI pull cheap, valuable tests
  forward, so a sprint closes more real risk per hour.
- **The result is explainable.** Every score is a sum of five visible numbers
  and named modifiers, so anyone can see why a finding is in NOW.
- **Teams can tune it.** A payments team can raise the risk weight; a team
  fighting flaky CI can lean on `FLAKY_CRITICAL`. The scale stays 1.0 to 5.0.

### Priority is not the same as blocking

The score orders work; it never fails a build. Only deterministic,
high-confidence rules (`blocking: true`, `source: tool`) fail `lacuna scan`.
Findings from the model-assisted audit never block, however high they score.
See [exit codes](scan-cli.md#exit-codes).
