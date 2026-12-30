# R-QPS v2: from tags to a working model

**Status:** direction accepted by Joe, 2026-12-30. Needs an ADR before code. **Based on:** Lacuna v1.0 (`ea01310`), tested 2026-12-30.
**Replaces:** sections 4.5 and 7 of [the product direction paper](test-gap-mcp-product-direction.md).

## The problem in one paragraph

R-QPS picks four sound sources, but v1 treats them as four labels on every finding. Only the Risk label is ever filled in. Quadrant, Pyramid and Size are empty on every finding, and four of the five scoring inputs are always 1. So the highest score any check can earn is 2.2, and every finding lands in LATER.

## What we measured

| Test | Result |
|---|---|
| Six public repos scanned (click, httpx, requests, typer, zod, kiro-rails) | 764 findings: 764 LATER, 0 NEXT, 0 NOW. None had a Q, P or S tag |
| "No test for this file" checked against real coverage (click, httpx) | 85 findings. 51 were not product code. Of the 34 that were, 30 already had 80% coverage or more |
| Backtest, two time windows, 8 to 9 Python projects: do flagged files get more bug fixes later? | Lacuna's current signal: AUC 0.46 and 0.47. A coin flip is 0.50. Recent churn plus branch count: 0.79 and 0.79. File length alone: 0.79 and 0.77 |
| Delete one function body at a time in ten Lacuna modules | 96 functions in 83 seconds. Six could be emptied with no test failing, including a whole detector (`_detect_weak_branch_coverage`) |

**Limits of the backtest:** "bug fix" means a commit message with a word like fix, bug or crash. Larger files get more commits of every kind. The projects are all popular open-source Python. It shows the current signal is not useful for ranking; it does not prove the new one is ideal. File length alone does about as well as the combined signal, so keep the formula simple.

## What is wrong with the model itself

1. **Risk is only half there.** The paper defines risk as likelihood and impact, then scores impact alone.
2. **The weighted sum lets easy beat important.** A payment gap with risk 5 and everything else 1 scores 2.2, LATER. A trivial gap with risk 1 and everything else 5 scores 3.8, NOW. Testability and ROI also count the same thing twice, and they push hard-to-test code down the list, which is often the code that most needs it.
3. **Quadrant and Pyramid describe a suite, not a finding.** "This portfolio is top-heavy" is true once per repo. As a per-finding tag it says nothing.
4. **The best checks have no pillar.** LG-01 and LG-02 are the only blocking rules. They ask whether anyone would see a failure. None of R, Q, P or S asks that.
5. **It is not really like STRIDE.** STRIDE is useful because it makes you ask six questions of every element. The closest thing Lacuna has is the six gap types. R-QPS decides priority; gap types find problems.

## The new model

Keep the name R-QPS. Change what each part does, and add one pillar.

| Part | v1 | v2 |
|---|---|---|
| **R** Risk | One number, set per rule | Impact x likelihood, both explained in the finding |
| **Q** Quadrant | Empty tag | One suite-level line: which kinds of testing are absent |
| **P** Pyramid | Empty tag | One suite-level line: where tests and time are spent |
| **S** Size | Empty tag | Observed size next to claimed size, for each test |
| **T** Trust | Missing | New: would a failure be seen? |

### Find: ask gap types of every element

This is the STRIDE-per-element idea applied to testing. Each cell is a check that exists, is planned, or is a known hole.

| Element | Missing | Weak | Brittle | Slow | Redundant | Misconfigured |
|---|---|---|---|---|---|---|
| Changed lines | changed-untested | pseudo-tested | - | - | - | - |
| Function or file | unmapped, coverage | branches, pseudo-tested | - | - | - | - |
| Parser or input edge | no-fuzz-test | hole: only valid input tested | - | - | - | - |
| Service boundary | hole: no contract test | hole: over-mocked | real HTTP | - | - | - |
| Test | - | no-assertion | sleeps, shared state | size-mismatch | redundant, stale | unrun-test |
| Gate or CI job | hole: no gate at all | - | retries | - | - | LG-01 to LG-06 |

`-` means the question does not apply. **A hole is a backlog item, not a failure.**

### Rank: impact x likelihood, then confidence

- **Impact (1 to 5)** is drafted by Lacuna from what the code does, then confirmed by a person in about two minutes. See [Setting impact](#setting-impact-without-a-blank-form). Today's name patterns match `key` and `process`, so `monkey.py` counts as security code.
- **Likelihood (1 to 5)** is measured: the average of a file's rank in the repo for commits in the last 12 months and for branch count, split into five equal bands. Add 1, up to 5, if changed lines have no covering test.
- **Exposure = impact x likelihood.**

| Tier | Rule |
|---|---|
| NOW | Exposure 15 or more, or any blocking Trust finding |
| NEXT | Exposure 8 to 14, or impact 5 at any likelihood |
| LATER | Everything else |
| CHECK | Would be NOW or NEXT, but confidence is low. Someone must confirm it first |

Effort (S, M, L) only orders work inside a tier. It never moves a finding between tiers. The cut-offs 15 and 8 are starting values; tune them with the backtest script.

**Keep it repeatable.** Measure the 12 months back from the HEAD commit date, not from today, so the same commit always gives the same output. CI often clones only the latest commit. When history is missing, use branch count alone and say so in the finding.

**No compatibility mode.** Lacuna has very few users, so the weighted score, its weights and its modifiers are removed, not kept beside the new ranking.

### Setting impact without a blank form

A config file people must fill in will stay empty or be wrong. So nobody writes this one, and nobody picks a number.

**1. Lacuna drafts it.** `lacuna impact init` reads imports, calls and class names, groups files into areas, and proposes a level with its evidence.

| What the code does | Drafted level |
|---|:---:|
| Takes or moves money, decides who gets in, handles secrets | 5 |
| Defines payment or order records, changes the database structure, deletes data | 4 |
| Saves data, answers outside requests, contacts people or other systems | 3 |
| None of these | 2 |

**2. It asks about the few areas that matter.** At most six, highest first. Each shows its evidence and asks one question: **"If this broke on a Friday night, what is the worst that happens?"**

| Answer | Level |
|---|:---:|
| Money, private data or access is at risk, or data is lost for good | 5 |
| Customers are blocked and someone must fix it now | 4 |
| Customers notice, but there is a workaround | 3 |
| Only our team notices | 2 |
| Nobody would mind for a week | 1 |
| Not sure | Keeps the draft |

**3. It asks two open questions** to catch what code cannot show: "Which part would you check first after a bad release?" and "Is anything here covered by a contract, a law or an audit?" Match each answer to an area; if none fits, ask which folder it lives in.

**4. It saves the answers with the reasons.** Everything not asked about keeps its draft level.

```json
{
  "schema_version": "1.0",
  "areas": [
    {
      "path": "src/billing/**",
      "impact": 5,
      "source": "confirmed",
      "answer": "Money, private data or access is at risk, or data is lost for good",
      "because": ["takes or moves money"],
      "evidence": ["src/billing/charge.py"]
    }
  ]
}
```

The file is `.lacuna/impact.json`, committed with the code. When two paths match a file, the longer one wins.

**Guards, because people will skip or rush it**

| Risk | What Lacuna does |
|---|---|
| Nobody runs the setup | The scan uses the draft and says "impact assumed" on each finding. It never falls back to one flat middle score |
| Everything is marked critical | If over a third of the areas asked about are level 5, it asks: "If these two broke together, which would you fix first?" and lowers the other |
| Someone lowers money or access code | It asks for a one-line reason and saves it |
| The code changes later | A scan reports new areas drafted at 4 or 5, and paths that no longer match. It asks only about those |
| An agent runs the setup | The agent may ask the questions, never answer them. Unanswered areas stay `drafted` |

**Two ways to run it, same questions:** in the terminal, or through your coding agent with two MCP tools, `impact_questions` and `record_impact_answer`. Add both to the `core` profile.

**Tested as a prototype** on three web apps. The first version marked 36 of 56 areas in healthchecks as critical, because it counted pages that only require a login. After fixing that, it marked 3 of 49. On django-oscar it drafts the payment app at level 4, which its imports alone did not reveal, but it falls outside the six areas asked about. The open questions exist to catch exactly that. It is still a rough draft: it marks healthchecks' GitHub integration as access code, for example. That is why a person confirms it. It reads Python well and JavaScript only by imports.

### Prove: a ladder of evidence

Each finding records the highest step that supports it. Confidence follows from the step, not from a hand-set value.

| Step | Evidence | Confidence |
|---|---|---|
| 1 | Name or pattern match | Low |
| 2 | Parsed code: imports, calls, assertions | Medium |
| 3 | Coverage shows it ran, or did not | High |
| 4 | We removed the code and no test failed | Proven |

`lacuna scan` works at step 1 for test gaps today. Step 3 is mostly wiring: the coverage readers exist, but the scan never calls them.

## New checks, most valuable first

1. **changed-untested.** Join `git diff` to coverage. Industry work with Munich Re found changed, untested code far more error-prone than unchanged code.
2. **pseudo-tested.** Empty one covered function, run only the tests that touch it, restore it. This is known as extreme mutation testing. It needs no mutation tool. Run it on changed functions only, as Google does with full mutation testing.
3. **unrun-test.** Compare the test files on disk with what the runner collects and what the gates call.
4. **Test-code checks inside the scan.** No assertion, fixed sleeps and live HTTP can all be found with Python's built-in `ast`. No Semgrep needed.
5. **stale-test and redundant-group.** In Lacuna's own suite, 199 of 405 tests share an identical line footprint with another test. That is a shortlist, not a verdict: tests with different inputs often share lines. Suggest a merge only when removing the test also loses no pseudo-tested check.

## How we will know v2 is better

| Measure | v1 today | Target |
|---|---|---|
| Later bug fixes, AUC of ranking | 0.46 | 0.70 or more |
| "Missing" findings on product code already 80% covered | 88% | Under 10% |
| Areas drafted at level 5, on a real app | Not measured | Under a third |
| Time to finish the impact questions | No setup exists | Under 3 minutes for a first-time user |
| Findings in more than one tier on a real repo | Never | Always, if there are 20 or more |
| Known-bad and known-good gate lines classified correctly | 1 of 10 | 10 of 10 |

Run these in CI against pinned repos. **A framework that cannot fail its own test is decoration.**

## Sources

- Pseudo-tested methods: [Vera-Perez et al.](https://arxiv.org/pdf/1807.05030), [industrial case study](https://arxiv.org/pdf/2103.08480)
- Mutation testing on changed lines: [Petrovic et al., Google](https://arxiv.org/pdf/2102.11378)
- Untested changes: [Eder et al.](https://wwwbroy.in.tum.de/publ/papers/AST13Hauptmann.pdf), [practice summary](https://conference.eurostarsoftwaretesting.com/did-we-do-the-right-tests/)
- Coverage and suite size, a later challenge to the 2014 result: [Chen et al., ASE 2020](https://homes.cs.washington.edu/~rjust/publ/mutants_faults_revisited_ase_2020.pdf)
