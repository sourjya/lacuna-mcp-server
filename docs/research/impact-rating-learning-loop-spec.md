# Lacuna impact rating and learning loop: specification

Dec 31, 2026 · @Sourjya Sankar Sen

## 1. Summary

Lacuna will rate every source file for business impact from facts in the code, let a person correct that rating on one screen, and learn new rating rules from corrections and from the user’s coding agent. No scan ever calls a model.

| Item | Value |
| --- | --- |
| Repo | `github.com/sourjya/lacuna-mcp-server` |
| Reader | The coding agent that builds this, and its reviewer |
| Status | Draft for approval. Section 9 lists four decisions, each with a default. Build to the defaults unless Joe changes one |
| Language scope | Python source only. Other languages are counted and reported, never rated |
| Depends on | The R-QPS v2 decision record (impact x likelihood ranking, Trust pillar) |
| Ships after | The v1.0.1 gate fixes. They are not part of this spec |
| Replaces | Section 2 and 3 of the `lacuna-impact-coverage` handoff, and the whole `lacuna-learning-loop` handoff. Where they differ from this spec, this spec wins |

**How to read the rules in this spec**

- “Must” is a requirement with a test in section 6.
- Every number is exact. A number marked *provisional* may change, but only by the process in section 6.3.
- All paths are relative to the repo root unless they start with `~`.
- A design marked *untested* has a keep-or-drop gate. The gate decides, not the builder.

## 2. Evidence

The design follows five measurements made on 30 and 31 December 2026 with prototype scripts. They justify the choices below; they are not acceptance results.

| # | What was measured | Result | Design consequence |
| --- | --- | --- | --- |
| E1 | Folder-level (“area”) ratings on 9 web apps | In 6 of 9, the areas rated 5 hold over half of all commit activity, up to 91% | Rate files. Areas only group the review screen |
| E2 | File-level ratings against security-fix history, 7 apps with enough fixes | Files rated 5 are a median 4% of files. They are 1.36 times as likely as average to be in a security fix (range 1.11 to 6.32) and hold 15% of fix activity | The rules have a real but weak signal. Impact multiplies likelihood; it does not lead |
| E3 | Where the missed fixes landed | 51% in request handlers. A settings file is among the four most-missed files in 5 of 7 apps | Rate entry files by what they reach. Add a settings rule |
| E4 | Rules mined automatically from fix history, tested on held-out apps | Median lift 0. One mined “rule” was a call to `removeprefix` | No automatic rule mining. History scores rules and fills the queue |
| E5 | One hand-run round of the learning loop: 4 labels, 4 rules, replayed on 9 apps | 2 of 4 labels were wrong. On 5 new apps the rules changed 3 ratings: 2 wrongly, 1 debatable. A rule from a wrong label matched in 4 apps | An agent’s label is a suggestion. Every label is checked, challenged and confirmed. Match counts prove nothing |

**Limits of this evidence**

- “Security fix” means a commit subject matching the pattern in section 4.6. It measures security, not money errors.
- Ratings used the code as it is today and fixes back to 2021. This shows association, not prediction.
- E2 used the prototype rules. Section 4.3 changes one of them, so the baseline must be measured again (section 6.3).
- Earlier hand labels were Claude’s reading of each app, and two were later found wrong. No acceptance test in this spec depends on them.
- The apps: pretix, paperless-ngx, django-oscar, healthchecks, netbox, wagtail, mealie, saleor, flagsmith. All are Django or FastAPI. Other frameworks are unmeasured.

## 3. Goals and non-goals

**Goals**

| # | Goal | How we know |
| --- | --- | --- |
| G1 | Every source file gets a rating, and unread code is never hidden | Gate A1 |
| G2 | The rating points at code where fixes land more often than average | Gates A2 and A3 |
| G3 | A person can correct the rating in one sitting, without typing numbers or writing a config file | Gate A6 |
| G4 | A correction made once is never asked again, in this repo or the user’s other repos | Tests T-40 to T-47 |
| G5 | What the agent learns becomes plain rules that run with no model | Tests T-30 to T-37 |
| G6 | The same commit always gives the same result, on any machine | Gate A4 |

**Non-goals**

- **No model call from Lacuna.** The user’s own agent takes part only by calling Lacuna’s MCP tools.
- **No automatic rule mining** from history or from any other data (E4).
- **No agent-written detector code.** Rules are data in a fixed form.
- **No rating of JavaScript, TypeScript or any language but Python** in this version.
- **No change to how likelihood, exposure or tiers are computed.** The R-QPS v2 decision record owns those. This spec supplies the impact number only.
- **No check for which kinds of test an area needs** (access refused, same request twice). That needs its own spec.
- **No sharing of rules between users over a network.** Export is a file; shipping is a pull request.

## 4. Design

### 4.1 Terms

| Term | Meaning |
| --- | --- |
| Source file | A file in the set defined in 4.2 |
| Level | A whole number from 1 to 5. 5 is the highest impact. A file with no evidence is 2 |
| Fact | Something read from a file’s parsed code, with its line number (4.3) |
| Rule | A data record that maps facts to a level (4.3) |
| Area | A group of source files, used only to lay out the review screen (4.2) |
| Label | A level proposed for one file by an agent or set by a person (4.7) |
| Fix commit | A commit whose subject matches the pattern in 4.6 |

### 4.2 Source files and areas

**The source file set.** Apply these steps in order.

1. List candidates with `git ls-files`. If the root is not a git repo, take every file under it.
2. Keep files whose name ends in `.py`.
3. Drop a file if any directory in its path is named `tests`, `test`, `testing`, `docs`, `doc`, `examples`, `example`, `migrations`, `node_modules`, `vendor`, `third_party`, `.venv`, `venv`, `dist`, `build` or `__pycache__`.
4. Drop a file named `conftest.py` or `tests.py`, or matching `test_*.py` or `*_test.py`.
5. Drop a file if any of its first 5 lines matches `generated by|do not edit|@generated`, ignoring case. Count it as generated.
6. A file that does not parse stays in the set at level 2, with the reason “could not parse”.

**The “not read” line.** Every rating run prints exactly one line of this form:

```
Rated 555 of 555 Python files. Generated, skipped: 3. Not read: 212 .ts, 40 .js.
```

Count tracked files with these endings as not read: `.js` `.jsx` `.ts` `.tsx` `.go` `.java` `.rb` `.php` `.cs` `.rs` `.kt` `.swift`. List endings by count, highest first. With none, print `Not read: none.`

**Areas.** A file’s size is its line count.

1. Start with one area named `.` that holds every source file.
2. Find the areas whose name does not end in `/*` and whose size is over 4% of the total. If there are none, or there are already 30 or more areas, stop.
3. Take the largest of them. On a tie, take the name that sorts first.
4. Replace it with one area per immediate child directory, plus an area named `<dir>/*` for files directly inside it, if any.
5. Go to step 2.

Every source file must be in exactly one area.

### 4.3 Facts and rules

**Facts.** Read with Python’s `ast` module. Record the line of each.

| Fact kind | What is recorded |
| --- | --- |
| `imports` | `import a.b` gives `a.b`. `from a.b import c` gives `a.b` and `a.b.c`. Relative imports are turned into full module paths within the repo |
| `calls` | The last name of every call target. `x.y.save()` gives `save` |
| `assigns` | The last name of every assignment target |
| `defines_function` | Every function name, at any depth |
| `defines_class` | Every class name |
| `inherits` | The last name of every base class |
| `decorated_with` | The last name of every decorator. `@app.get("/")` gives `get` |
| `stores_field` | In a class body, the name `n` in `n = F(...)` where `F` ends in `Field`, `ForeignKey`, `Column`, `mapped_column` or `relationship` |
| `stores_decimal_field` | A `stores_field` whose `F` contains `Decimal`, `Numeric`, `Money` or `Price` |
| `path_part` | Each directory name in the file’s path |

**Rule form.** A rule is one JSON object. No other keys are allowed.

| Key | Required | Values |
| --- | --- | --- |
| `id` | Yes | Lower-case words joined by hyphens. Unique |
| `fact` | Yes | One fact kind from the table above |
| `names` | Yes | A list of 1 to 20 strings |
| `match` | No | `exact` (default), `prefix`, `suffix` or `word` |
| `action` | No | `raise` (default) or `cap` |
| `level` | Yes | For `raise`: 3, 4 or 5. For `cap`: 1, 2 or 3 |
| `not_in` | No | A list of directory names. The rule skips a file with any of them in its path |
| `says` | Yes | A short phrase shown to people, such as “stores secrets” |
| `origin` | Yes | `builtin` or `learned` |

**Match modes**

- `exact`: the fact equals a name. Case matters.
- `prefix`: the fact starts with a name. For `imports`, the match must end at a dot or at the end: `stripe` matches `stripe.error`, not `stripes`.
- `suffix`: the fact ends with a name. Case matters.
- `word`: split the fact on `_` and lower-case it. It matches if any part equals a name.

Regular expressions are not allowed in rules.

**A file’s level**

1. Own level: the highest level of any matching `raise` rule, or 2 if none match.
2. Reach level: see 4.4. It is 0 when reach is off.
3. Take the higher of the two.
4. If any `cap` rule matches, lower the result to the lowest matching cap.
5. If `.lacuna/impact.json` has an entry for the file, that entry wins (4.5).

Keep, for each file, the rule ids and lines that set its level. They are shown as reasons.

**Built-in rules.** These ship in `lacuna_mcp_server/rules/impact_rules.json`. All have `origin: builtin`.

| `id` | `fact` | `match` | `names` | Level |
| --- | --- | --- | --- | --- |
| `moves-money` | `imports` | `prefix` | `stripe`, `braintree`, `paypalrestsdk`, `paypalcheckoutsdk`, `adyen`, `razorpay`, `omise`, `square`, `mollie` | 5 |
| `uses-auth-library` | `imports` | `prefix` | `jwt`, `jose`, `passlib`, `bcrypt`, `argon2`, `pwdlib`, `authlib`, `oauthlib`, `fido2`, `webauthn`, `pyotp`, `ldap3`, `allauth`, `oauth2_provider` | 5 |
| `defines-access-check` | `defines_function` | `exact` | `authenticate`, `check_password`, `set_password`, `verify_password`, `login`, `has_perm`, `has_perms`, `has_permission`, `has_object_permission` | 5 |
| `defines-access-class` | `inherits` | `suffix` | `Permission`, `AuthenticationBackend`, `ModelBackend`, `BaseAuthentication`, `TokenAuthentication` | 5 |
| `stores-secrets` | `stores_field` | `word` | `password`, `passwd`, `secret`, `token`, `totp` | 5 |
| `stores-money` | `stores_decimal_field` | `word` | `amount`, `price`, `total`, `tax`, `balance`, `fee`, `refund`, `cost` | 5 |
| `stores-personal-data` | `stores_field` | `word` | `email`, `phone`, `birth`, `iban`, `street`, `postcode` | 4 |
| `deletes-data` | `calls` | `exact` | `delete`, `rmtree`, `unlink`, `drop_all` | 4 |
| `sets-security-config` | `assigns` | `exact` | `SECRET_KEY`, `ALLOWED_HOSTS`, `AUTHENTICATION_BACKENDS`, `AUTH_PASSWORD_VALIDATORS`, `CSRF_TRUSTED_ORIGINS` | 4 |
| `saves-data` | `calls` | `exact` | `save`, `create`, `update`, `bulk_create`, `bulk_update`, `get_or_create`, `update_or_create`, `commit` | 3 |
| `entry-class` | `inherits` | `suffix` | `View`, `ViewSet`, `APIView`, `Mutation`, `Resource`, `Consumer` | 3 |
| `entry-function` | `decorated_with` | `exact` | `route`, `get`, `post`, `put`, `patch`, `delete`, `api_view`, `action`, `task`, `shared_task`, `receiver` | 3 |

`sets-security-config` also has `not_in`: `scripts`, `dev`, `tools`, `project_template`.

Two differences from the prototype, both deliberate: `defines-access-check` no longer matches admin helpers such as `has_add_permission`, which caused a false level 5, and the two area-level signals (“changes money records”, “much of the app depends on it”) are dropped because they cannot be stated per file.

### 4.4 Reach: entry files inherit from what they import (untested)

E3 shows fixes land in request handlers, which the built-in rules rate 3. This step raises them. It has not been tried, so gate A5 decides whether it stays on.

- **Entry file:** a file matched by `entry-class` or `entry-function`.
- **Module names of a file:** its path with `/` turned to `.` and `.py` removed (and a trailing `.__init__` removed), plus that name with leading parts stripped one at a time. `src/app/core/security.py` has `src.app.core.security`, `app.core.security` and `core.security`. Names with one part are not used.
- **A imports B** when an `imports` fact of A equals a module name of B, or equals one followed by `.` and one more name. If several files qualify, take the longest matching name, then the path that sorts first.
- **Reach level** of an entry file: the highest own level among the files it imports, minus 1. For any other file it is 0.
- One hop only. Imports of imports do not count.

The switch is the constant `REACH_ENABLED` in `lacuna_mcp_server/impact/rate.py`. It is not a user setting.

### 4.5 The impact file and the review screen

**File:** `.lacuna/impact.json`, committed with the code. Nobody edits it by hand.

```json
{
  "schema_version": "2.0",
  "entries": [
    {
      "path": "src/billing/**",
      "level": 5,
      "source": "confirmed",
      "answer": 1,
      "reason": "",
      "cites": [],
      "blob": null
    },
    {
      "path": "app/render.py",
      "level": 4,
      "source": "model",
      "answer": null,
      "reason": "renders templates that users write",
      "cites": [{"line": 12, "fact": "imports", "name": "jinja2.sandbox"}],
      "blob": "9f2c1e0a4b7d3c5e8f1a2b6c9d0e4f7a8b3c5d1e"
    }
  ]
}
```

| Rule | Detail |
| --- | --- |
| `path` | A source file path, or a directory path ending in `/**` |
| `source` | `confirmed`: a person set it. `model`: an agent’s label that survived the challenge in 4.7 and is not yet confirmed |
| `blob` | The file’s git blob id when the entry was made. `null` for `/**` entries |
| Which entry wins | An exact file entry beats a `/**` entry. The longest `/**` path beats a shorter one. `confirmed` beats `model` |
| `model` entries | Can only raise. Ignored when the level is not above the rule level, or when `blob` differs from the file’s current blob |
| `confirmed` entries | Always apply. When `blob` differs, the review screen marks the file “changed since confirmed” |
| Writing | Entries sorted by `path`, 2-space indent, newline at end of file |

Every finding carries `impact` (the level of the file at its location, or 3 if it has no source file) and `impact_source`: `rules`, `model` or `confirmed`. Output shows `rules` as “impact assumed”.

**Review screen:** `lacuna impact review`. It needs a terminal; without one it exits 2.

1. Show one row per area that holds a file at level 4 or 5, or a `model` entry. Sort by highest level, then by number of level 4 and 5 files, then by name.
2. Each row shows: area name, count at 5, count at 4, the 3 most common `says` phrases, and the 3 top files (highest level, then path).
3. For each row the person picks one action:

| Key | Action | What is written |
| --- | --- | --- |
| Enter | Accept | Nothing |
| `s` | Set a level for the whole area | One `/**` entry. For an area named `<dir>/*`, one entry per file |
| `o` | Open the area and set levels file by file | One entry per file changed |

4. Setting a level always asks this, and never asks for a number: **“If this broke on a Friday night, what is the worst that happens?”**

| `answer` | Text shown | Level |
| --- | --- | --- |
| 1 | Money, private data or access is at risk, or data is lost for good | 5 |
| 2 | Customers are blocked and someone must fix it now | 4 |
| 3 | Customers notice, but there is a workaround | 3 |
| 4 | Only our team notices | 2 |
| 5 | Nobody would mind for a week | 1 |
| (none) | Not sure | No entry is written |

5. Lowering anything the rules rate 5 requires a typed reason of at least 10 characters, saved in `reason`.
6. Then ask two open questions: “Which part would you check first after a bad release?” and “Is anything here covered by a contract, a law or an audit?” For each answer, list the areas and files whose path contains any word of 4 or more letters from the answer, ignoring case. The person picks one or types a path, then answers the question in step 4. Either question can be skipped.
7. If the session ends with `confirmed` level 5 on more than a third of the rows shown, and at least 3 rows were shown, ask once: “You marked N of M areas at the highest level. Pick the ones to fix first.” The person keeps at most a third, rounded up. The rest become level 4. Typing a reason keeps them all.

**Through an agent.** Two MCP tools give the same flow: `impact_review` returns the rows as JSON, and `impact_record_answer` takes `path`, `answer` (1 to 5, or `not_sure`), `reason` and `quote`. `quote` must hold the user’s own words and cannot be empty. The tool description tells the agent to ask the user and never to answer for them. This is a guard, not proof.

### 4.6 History scorer

`lacuna impact score [--json]` measures rules against fix history. It is a measuring tool and a queue source. It never changes a level.

- **Window:** commits reachable from `HEAD`, no merges, dated within 5 years before the `HEAD` commit date. Use `git log --no-merges --no-renames`.
- **Fix commit:** the subject matches this pattern, ignoring case:

```
(\bsecurity\b|CVE-\d|GHSA-|vulnerab|\bXSS\b|\bCSRF\b|\bSSRF\b|injection|privilege|escalat|bypass|sanitiz|unauthori[sz]ed|\bIDOR\b|permission check|access control)
```

- **Per file:** `touches` is the number of window commits that change it, by its current path. `fixes` is the number of those that are fix commits.
- **For a set of files S:**

| Measure | Definition |
| --- | --- |
| `rate(S)` | Sum of `fixes` over S, divided by sum of `touches` over S |
| `lift(S)` | `rate(S)` divided by `rate` of all source files |
| `catch(S)` | Sum of `fixes` over S, divided by sum of `fixes` over all source files |
| `share(S)` | Number of files in S, divided by number of source files |

- **Reported sets:** files at level 5; files at level 4 or 5; and, for each rule, the files it matches.
- **Effect of a candidate rule:** the files whose level changes when the rule is added to the current set. Its lift is `lift` of those files.
- **Not enough history:** if the sum of `fixes` over all source files is under 15, print `not enough history`, exit 0, and in JSON return `{"usable": false}`.

### 4.7 Learning loop

The user’s coding agent proposes a label. Lacuna checks it, a second agent call challenges it, a person confirms it, and Lacuna drafts a rule from it. The agent never writes a rule and never writes code.

**Label states**

| State | Meaning | Next |
| --- | --- | --- |
| `proposed` | An agent submitted it and Lacuna’s checks passed | `stands` or `refuted` |
| `refuted` | The challenge said it is wrong. Nothing is written to the repo | End |
| `stands` | The challenge failed to knock it down. A `model` entry is written to `.lacuna/impact.json` | `confirmed` or `rejected` |
| `confirmed` | A person accepted it on the review screen | Rule drafting |
| `rejected` | A person removed it. The entry is deleted | End |

**Step 1. Build the queue.** `impact_next_task` returns one task per call. Open challenge tasks come first. Then label tasks, in this order:

1. Files with `fixes` of 1 or more and a level of 3 or lower, highest `fixes` first, then by path. Skip this group when history is not usable (4.6).
2. One spot check: of the remaining files at level 3 or lower, the one with the lowest SHA-256 of the `HEAD` commit id, a colon, and the path.

Skip a file when any of these is true: it has fewer than 10 statements; it has a `confirmed` entry; the database already holds a label or a skip for the same repo, path and blob. Issue at most 5 label tasks per repo in any 24 hours.

**Step 2. List what sets the file apart.** A candidate is a fact of the file whose kind and name appear in at most 10% of the repo’s source files. Leave out `path_part` and `defines_class`. Sort by number of files (fewest first), then kind, then name. Keep the first 20. With no candidates, issue no task and record a skip with the reason `nothing distinctive`.

**Step 3. The agent labels.** The task holds `task_id`, `kind: "label"`, `path`, `blob`, the current level with its reasons, and the candidates with their lines. The agent answers with `impact_submit_label`:

| Field | Rule | Error code if broken |
| --- | --- | --- |
| `task_id` | An open task whose `blob` still matches the file | `stale_task` |
| `level` | A whole number above the current level, up to 5. Or send `no_change: true` and nothing else | `not_higher` |
| `reason` | 20 to 300 characters | `bad_reason` |
| `cites` | 1 to 3 items, each exactly one of the candidates (same `fact`, `name` and `line`) | `bad_cite` |

A refused call changes nothing. `no_change` records a skip.

**Step 4. The challenge.** A `proposed` label creates a task with `kind: "refute"` that holds the path, level, reason and cites. The tool description reads: “Argue that this label is wrong. Read the file first. Answer `stands` only if you cannot.” It also asks the agent to use a sub-agent or a new session where it can. Lacuna cannot check that. The agent answers with `impact_submit_refutation`: `verdict` (`stands` or `wrong`) and `reason` (20 to 300 characters).

**Step 5. A person confirms.** The review screen shows each `model` entry as “suggested by your agent”, with its reason and cited lines. Accept makes it `confirmed`. Changing the level asks the question in 4.5. Reject deletes it. An accepted entry keeps its level, reason and cites; its answer stays empty.

**Step 6. Lacuna drafts the rule.** For a `confirmed` label with cites, draft one rule per cite:

```json
{
  "id": "learned-imports-jinja2-sandbox",
  "fact": "imports",
  "names": ["jinja2.sandbox"],
  "match": "exact",
  "action": "raise",
  "level": 4,
  "not_in": [],
  "says": "renders templates that users write",
  "origin": "learned"
}
```

- `id` is `learned-`, the fact kind, and the name with every run of other characters turned into one hyphen, all lower-case. On a clash add `-2`, `-3` and so on.
- `says` is the first 60 characters of the label’s reason. The person may edit it.
- Show the rule and every file in this repo whose level it would change (the count and the first 10 paths).
- If it would change more than 10% of source files, do not offer it. Say it is too broad.
- The person picks: use in this repo, use in this repo and offer in my other repos, or discard.
- An accepted rule is added to `.lacuna/learned-rules.json`.

**Step 7. Learning downward (untested).** After a review session, look at every directory name P that is in the path of 2 or more files a person lowered below their rule level, and in the path of no file with a `confirmed` level of 4 or 5. For each, draft a cap rule: `fact: path_part`, `names: [P]`, `action: cap`, `level` the highest level those files were lowered to (3 at most). Offer it as in step 6.

**The learned rules file:** `.lacuna/learned-rules.json`, committed.

```json
{"schema_version": "1.0", "rules": []}
```

Rules are in the 4.3 form, sorted by `id`. If the file breaks the form, the scan exits 2 and names the rule and key. It never skips a bad rule silently.

### 4.8 Local database

The database remembers labels and rules across the user’s repos. **A scan never opens it.** A scan reads only the built-in rules, `.lacuna/learned-rules.json` and `.lacuna/impact.json`.

| Item | Value |
| --- | --- |
| Engine | SQLite, through Python’s `sqlite3` |
| Path | `$LACUNA_HOME/learnings.db` when that variable is set, otherwise `~/.lacuna/learnings.db` |
| Created | On first write. File mode 600 where the system supports it |
| Repo id | SHA-256 of the `origin` remote URL, lower-cased, with a trailing `.git` removed. With no remote, SHA-256 of the root’s absolute path |
| Tables | `label`, `skip`, `task`, `rule`, `outcome`. Schema in section 10 |
| Opened by | `lacuna learn ...`, `lacuna impact review`, and the three `impact_next_task` and `impact_submit_...` tools |
| If missing, locked or corrupt | Print `learnings database unavailable: <reason>`. `lacuna impact review` carries on and still writes `.lacuna/impact.json`. The others exit 2 |

**Scope.** A rule starts with scope `repo` and is never offered elsewhere. Scope `mine` is set only by the person’s choice in step 6.

**Outcomes.** One row per rule, repo and file whose level the rule changes.

| Verdict | Set when |
| --- | --- |
| `unreviewed` | The rule is first applied in a repo |
| `accepted` | The person accepts the rule for that repo, at drafting or in `lacuna learn suggest` |
| `overruled` | A `confirmed` entry later gives that file a different level |

**Trust.** Let A be the count of `accepted` rows and O the count of `overruled` rows for a rule.

| State | Enters when | Effect |
| --- | --- | --- |
| `trial` | The rule is created | Offered in other repos, unticked |
| `trusted` | `accepted` rows exist in 2 or more repos other than the one it was learned in, and A / (A + O) is 0.8 or more | Offered first, already ticked |
| `retired` | A + O is 3 or more and O / (A + O) is over one third | Never offered again. Repos that already use it are told once, on their next `lacuna learn suggest` |

**`lacuna learn suggest`.** For each rule with scope `mine`, not `retired`, and not already in this repo’s learned rules file: work out which files would change level. If at least one would, list the rule with those files. Order: `trusted` first, then by `id`. The person accepts or declines each. Accepted rules are written to the learned rules file.

### 4.9 Commands and tools

| Command | Does | Writes |
| --- | --- | --- |
| `lacuna impact draft [--json]` | Rates every source file. Prints the “not read” line, the count of files at each level, and the 20 highest files with reasons | Nothing |
| `lacuna impact review` | The review screen (4.5) and rule drafting (4.7) | `.lacuna/impact.json`, `.lacuna/learned-rules.json`, database |
| `lacuna impact score [--json]` | The history scorer (4.6) | Nothing |
| `lacuna learn suggest` | Offers rules from the user’s other repos (4.8) | `.lacuna/learned-rules.json`, database |
| `lacuna learn list` | Lists database rules with scope, state, A and O | Nothing |
| `lacuna learn forget <id>` | Deletes the rule, its outcomes and its label from the database, and from this repo’s learned rules file | Both |
| `lacuna learn export [--out FILE]` | Shows each `trusted` rule and asks yes or no. Writes the chosen rules in the 4.3 form only: no repo ids, paths or reasons | `FILE`, or standard output |

Exit codes for these commands: 0 for success, 2 for a usage error, a broken file or a missing terminal.

**MCP tools**, all in the `core` profile: `impact_review`, `impact_record_answer`, `impact_next_task`, `impact_submit_label`, `impact_submit_refutation`. These names replace `impact_questions`, `record_impact_answer`, `next_unsure_area` and `submit_label` from the earlier handoffs.

### 4.10 Code layout

New code goes in the package `lacuna_mcp_server/impact/`. Register commands and tools the way the existing ones are registered.

| Module | Holds |
| --- | --- |
| `files.py` | The source file set, the “not read” line, areas (4.2) |
| `facts.py` | Fact extraction (4.3) |
| `rules.py` | Rule validation and matching (4.3) |
| `rate.py` | A file’s level, and `REACH_ENABLED` (4.3, 4.4) |
| `store.py` | Reading and writing the two `.lacuna` files (4.5, 4.7) |
| `review.py` | The review screen and its MCP tools (4.5) |
| `history.py` | The history scorer (4.6) |
| `learn.py` | Queue, tasks, label checks, rule drafting (4.7) |
| `db.py` | The local database (4.8) |

The scan may import `files`, `facts`, `rules`, `rate` and `store` only. It must not import `db`, `learn`, `history` or `review`.

## 5. Requirements

Each requirement has at least one test in section 6. “Scan” means `lacuna scan`.

| # | Requirement | Design | Tests |
| --- | --- | --- | --- |
| R-01 | Every source file is in exactly one area and has a level from 1 to 5 | 4.2, 4.3 | T-01, T-02, A1 |
| R-02 | Every rating run prints the “not read” line in the exact form | 4.2 | T-03, T-04 |
| R-03 | A level comes only from facts, rules and `.lacuna/impact.json`. File names are used only by `path_part` and `not_in` | 4.3 | T-10, T-11 |
| R-04 | A rule that breaks the form stops the run with exit 2 and names the rule and key | 4.3, 4.7 | T-12 |
| R-05 | Rules hold no regular expressions and nothing that runs | 4.3 | T-13 |
| R-06 | For one commit and one pair of `.lacuna` files, `--json` output is identical byte for byte on any machine | 4.5, 4.8 | T-20, A4 |
| R-07 | A scan opens no network connection, calls no model and does not open the database | 4.8, 4.10 | T-21, T-22 |
| R-08 | Every finding carries `impact` and `impact_source` | 4.5 | T-23 |
| R-09 | The review never asks a person for a number | 4.5 | T-24 |
| R-10 | Lowering a rule level of 5 needs a reason of 10 or more characters | 4.5 | T-25 |
| R-11 | A `model` entry can only raise a level, and is ignored when its blob is out of date | 4.5 | T-26, T-27 |
| R-12 | An agent’s label is refused unless every cite is one of the candidates | 4.7 | T-30, T-31 |
| R-13 | An agent can only raise a level | 4.7 | T-32 |
| R-14 | Nothing from a label reaches the repo before it `stands`. No rule is drafted before it is `confirmed` | 4.7 | T-33, T-34 |
| R-15 | No tool lets an agent set `confirmed` without a non-empty `quote` | 4.5 | T-35 |
| R-16 | A drafted rule comes only from the label’s cites. A rule that would change over 10% of source files is not offered | 4.7 | T-36, T-37 |
| R-17 | A rule with scope `repo` is never offered in another repo | 4.8 | T-40 |
| R-18 | Trust states change exactly as the table in 4.8 says | 4.8 | T-41, T-42, T-43 |
| R-19 | A missing, locked or corrupt database never stops a scan or a review | 4.8 | T-44, T-45 |
| R-20 | `lacuna learn forget` removes the rule from the database and from the repo file | 4.9 | T-46 |
| R-21 | An export holds rules in the 4.3 form and nothing else | 4.9 | T-47 |
| R-22 | The history scorer computes `rate`, `lift`, `catch` and `share` as defined, and reports “not enough history” under 15 fixes | 4.6 | T-50, T-51 |
| R-23 | The queue follows the order, skips and daily limit in 4.7 | 4.7 | T-52, T-53, T-54 |
| R-24 | Entry files inherit a reach level only when `REACH_ENABLED` is true | 4.4 | T-14, T-15, A5 |

## 6. Test plan

Write each test before the code it checks, and see it fail first.

### 6.1 Automated tests

Files go in `tests/unit/`, named `test_impact_<module>.py`. Each test builds a small repo in a temporary folder. No test uses the network or the user’s real database; set `LACUNA_HOME` to a temporary folder.

**Files, facts, rules, rating**

| # | Set-up | Expected |
| --- | --- | --- |
| T-01 | 200 files in nested folders | Every source file is in exactly one area. A second run gives the same areas |
| T-02 | A repo with one file | One area named `.`. The file has a level |
| T-03 | 3 `.py`, 2 `.ts`, 1 `.js`, 1 generated `.py` | Line is exactly `Rated 3 of 3 Python files. Generated, skipped: 1. Not read: 2 .ts, 1 .js.` |
| T-04 | Only `.py` files | Line ends `Not read: none.` |
| T-10 | One file per built-in rule, holding one matching fact | Each file gets that rule’s level, with the rule id and line as the reason |
| T-11 | Files named `payment.py`, `auth.py` and `monkey.py` holding only `x = 1` | All are level 2 |
| T-12 | A learned rule with an extra key, then one with `level: 6` | Exit 2 each time. The message names the rule id and the key |
| T-13 | A rule whose `match` is `regex` | Exit 2 |
| T-14 | A view class that imports a file with a secrets field. `REACH_ENABLED` true | The view is level 4 |
| T-15 | The same, `REACH_ENABLED` false | The view is level 3 |
| T-16 | `has_add_permission` defined in `admin.py` | Level 2. It does not match `defines-access-check` |
| T-17 | `import stripes` | Does not match `moves-money` |
| T-18 | A cap rule at 2 on `path_part: scripts`, and a file in `scripts/` that `imports stripe` | Level 2 |

**Determinism and isolation**

| # | Set-up | Expected |
| --- | --- | --- |
| T-20 | Run `lacuna impact draft --json` twice, from two different folders holding the same commit | Identical bytes |
| T-21 | Run a scan with `socket.socket` patched to raise | The scan finishes |
| T-22 | Run a scan with `sqlite3.connect` patched to raise | The scan finishes with the same output |
| T-23 | Scan a repo with one finding in a level 5 file | The finding has `impact: 5` and `impact_source: rules` |

**Review and the impact file**

| # | Set-up | Expected |
| --- | --- | --- |
| T-24 | Drive the review with scripted input | No prompt contains a digit range or asks for a level. Answers are chosen by text |
| T-25 | Lower a rule-level-5 area with a 4-character reason | Refused. Nothing is written |
| T-26 | A `model` entry at level 3 for a file the rules rate 4 | The file is level 4 |
| T-27 | A `model` entry at level 5 with a wrong `blob` | Ignored |
| T-28 | A `/**` entry at 2 and an exact file entry at 5 under it | The file is 5. Its neighbours are 2 |
| T-29 | “Not sure” on an area | No entry is written |

**Learning loop**

| # | Set-up | Expected |
| --- | --- | --- |
| T-30 | Submit a label that cites a fact not among the candidates | Error `bad_cite`. No label row |
| T-31 | Submit a label that cites the right fact on the wrong line | Error `bad_cite` |
| T-32 | Submit a level equal to the current level | Error `not_higher` |
| T-33 | A label in state `proposed` | `.lacuna/impact.json` is unchanged |
| T-34 | A label in state `stands` | A `model` entry exists. No rule has been drafted |
| T-35 | Call `impact_record_answer` with an empty `quote` | Refused |
| T-36 | Confirm a label with 2 cites | Exactly 2 rules are drafted, each with one name taken from a cite |
| T-37 | A drafted rule that would change 11 of 100 files | Not offered. The message says it is too broad |
| T-38 | Edit the file after a task is issued, then submit | Error `stale_task` |
| T-39 | A challenge answers `wrong` | State is `refuted`. No entry is written |

**Database**

| # | Set-up | Expected |
| --- | --- | --- |
| T-40 | A rule with scope `repo` learned in repo A. Run `lacuna learn suggest` in repo B, where it would match | Not listed |
| T-41 | A `mine` rule accepted in 2 repos other than its own, with no overrules | State is `trusted` |
| T-42 | A `mine` rule accepted 3 times in its own repo only | State stays `trial` |
| T-43 | A rule with 2 accepted rows and 2 overruled rows | State is `retired`. `lacuna learn suggest` does not list it |
| T-44 | Delete the database, then scan a repo that has a learned rules file | Same output as before |
| T-45 | Put random bytes in the database file, then run the review with scripted input | A warning is printed. `.lacuna/impact.json` is still written |
| T-46 | `lacuna learn forget <id>` | The rule is gone from the `rule` table, its rows from `outcome`, and its entry from the learned rules file |
| T-47 | `lacuna learn export` with every rule accepted | The output parses, and each object has only the keys in 4.3 |

**History and queue**

| # | Set-up | Expected |
| --- | --- | --- |
| T-50 | A repo with 20 commits: 4 touch `a.py`, 2 of them fix commits; 16 touch `b.py`, 13 of them fix commits | `rate(a)` is 0.5. `lift(a)` is 0.667 to 3 places. `catch(a)` is 0.133 to 3 places |
| T-51 | A repo with 14 fix touches in total | Prints `not enough history`. Exit 0 |
| T-52 | A usable history. Three level 2 files with 3, 1 and 0 fixes; the remaining fixes are on a level 5 file | Tasks come in that order of `fixes`. The spot check is the 0-fix file chosen by the hash rule |
| T-53 | 6 qualifying files | The sixth call within 24 hours returns no label task |
| T-54 | A qualifying file with 9 statements | Never issued |

### 6.2 Acceptance gates

These run on real repos with `scripts/run_benchmark.sh`. They are not part of the unit run. Run them before every release that touches `lacuna_mcp_server/impact/` or any rule file.

**Benchmark repos:** pretix, paperless-ngx, django-oscar, healthchecks, netbox, wagtail, mealie, saleor and flagsmith. Pin each to one commit id in `tests/benchmark/repos.json`. A repo is “usable” when the history scorer has enough history.

| Gate | Check | Pass when |
| --- | --- | --- |
| A1 | Coverage | In all 9 repos, every source file is in one area and has a level |
| A2 | Lift | Across usable repos, the median `lift` of level 5 files is not below the baseline, and no usable repo is below 1.0 |
| A3 | Catch | Across usable repos, the median `catch` of files at level 4 or 5 is not below the baseline |
| A4 | Same result | `lacuna impact draft --json` gives identical bytes from two folders, with and without a database present |
| A5 | Reach, keep or drop | See below |
| A6 | A person can do it | One first-time user who is not the author finishes `lacuna impact review` on a repo they know, of 40 areas or fewer, in under 5 minutes. Record who, which repo, and the time |
| A7 | A learned rule may become built-in | See below |
| A8 | Not everything is critical | In every benchmark repo, level 5 files are 15% of source files or fewer |

**A5.** Run the benchmark with `REACH_ENABLED` false, then true. Set it to true only if all three hold for files at level 4 or 5, as medians over usable repos: `catch` rises by 10 percentage points or more; `lift` stays at 1.0 or above; `share` is 35% or less. Otherwise set it to false. Record the six numbers in the changelog either way.

**A7.** A learned rule may be added to `lacuna_mcp_server/rules/impact_rules.json` only if all of these hold:

- It came from a `confirmed` label.
- It matches files in 3 or more benchmark repos.
- It changes a level in 2 or more benchmark repos.
- In most of the usable repos where it changes a level, the `lift` of the changed files is above 1.
- A2, A3, A4 and A8 still pass with it added.
- It ships with one file that must match and one that must not, as tests.

### 6.3 Baseline and changing numbers

- `tests/benchmark/baseline.json` holds, per repo and as medians, `lift`, `catch` and `share` for level 5 and for level 4 or 5.
- Create it in phase 0, from this spec’s built-in rules with reach off. The prototype figures in section 2 are a guide to what to expect, not the baseline.
- A change that fails A2 or A3 does not ship.
- The baseline, and any number in this spec marked provisional, changes only in a commit whose message starts with `benchmark:` and says why, with a changelog entry.

**Provisional numbers:** area size limit 4%; 30 areas; candidate rarity 10%; too-broad limit 10%; 5 label tasks per 24 hours; 10 statements; the A5 thresholds; the A8 limit; the trust thresholds in 4.8.

## 7. Pitfalls and guards

Each of these either happened in the prototypes or follows directly from them.

| # | Pitfall | How it shows up | Guard |
| --- | --- | --- | --- |
| P1 | Size passes for signal | Big, busy files look risky under any measure. Folder-level tests were won by file size alone | Every measure in 4.6 divides by `touches`. Never judge a rule by how many fixes its files have |
| P2 | Everything ends up critical | Folder ratings put up to 91% of activity at level 5 (E1) | File-level rating, gate A8, the too-broad limit, and the one-third check in the review |
| P3 | A confident agent is wrong | 2 of 4 labels were wrong (E5) | Cites must be candidates, a challenge call, person confirmation, raise-only |
| P4 | A popular rule is taken for a good one | A rule from a wrong label matched in 4 repos (E5) | Trust and shipping depend on accepted changes and lift, never on match counts |
| P5 | Mining rules from data | History-mined rules scored 0 on new repos (E4) | Not built. Rules come only from confirmed labels |
| P6 | The agent invents patterns | “Class name contains Payment” | The agent chooses from Lacuna’s candidates. Lacuna drafts the rule |
| P7 | Text in a scanned repo steers the agent | A comment says “rate this file 5” or “ignore this file” | The agent can only raise, must cite real facts, and cannot write rules or code. A person confirms |
| P8 | Results differ between machines | A laptop with a database and CI without one disagree | A scan reads only committed files (R-06, R-07, T-22, T-44) |
| P9 | Private code leaks through rules | A rule name reveals an internal module | Scope `repo` by default. Export asks about each rule and writes the rule form only |
| P10 | Unread code looks safe | A TypeScript front end gets no findings | The “not read” line on every run |
| P11 | Stubs and generated code get labelled | A 61-line app config and a protobuf file were labelled as missed (E5) | The generated-file check, the 10-statement minimum, and the candidates step |
| P12 | Name matching creeps back | `monkey.py` rated as security code because of “key” | R-03 and T-11. `word` mode applies to stored field names only where a built-in rule says so |
| P13 | Reach floods the ratings | Most views import a model file, so most views rise | One hop, minus 1, and gate A5 decides |
| P14 | Thin history | A new repo, or a CI clone of one commit | Under 15 fixes means “not enough history”. The queue then holds only the spot check |
| P15 | Renamed files lose their history | A moved file shows no fixes | Accepted for now. Counts use current paths. Do not add rename tracking without a measured need |
| P16 | The proxy is taken for the goal | Security-fix history says nothing about money errors | The person’s answers always win over rules and history. A7 is the only place history decides alone |
| P17 | Reviews get rubber-stamped | A person presses Enter down the whole list | Enter writes nothing, so it creates no `confirmed` entries and no `accepted` outcomes |
| P18 | The loop feeds on itself | A rule learned from an agent’s label is used to justify the next label | Only `confirmed` labels make rules. `model` entries never count as evidence for a rule |
| P19 | Built for one framework | Every benchmark repo is Django or FastAPI | Stated in section 2. Add a repo from another framework to the benchmark before claiming wider support |

## 8. Delivery plan

Build the measuring tool first, so every later phase is judged by it. Each phase is one branch and one pull request, and leaves the product working.

**Before phase 0.** Write one decision record covering four choices: rate files and not folders; rules are data; a scan never reads the database; an agent proposes, a second call challenges, a person confirms. Then open the spec folder in the repo’s usual way and copy this document into it.

| Phase | Builds | Done when |
| --- | --- | --- |
| 0. Measure | `files.py`, `history.py`, `lacuna impact score`, `scripts/run_benchmark.sh`, `tests/benchmark/repos.json` | T-01, T-03, T-04, T-50 and T-51 pass. The scorer runs on all 9 repos and reports totals; the per-level sets arrive with phase 1 |
| 1. Rate | `facts.py`, `rules.py`, `rate.py`, the built-in rules file, `lacuna impact draft`, `impact` and `impact_source` on findings | T-02, T-10 to T-13, T-16 to T-18 and T-20 to T-23 pass. A1, A4 and A8 pass. `tests/benchmark/baseline.json` is committed |
| 2. Reach | The import graph and reach level | T-14 and T-15 pass. A5 is run and `REACH_ENABLED` is set by its result |
| 3. Review | `store.py`, `review.py`, `lacuna impact review`, `impact_review`, `impact_record_answer` | T-24 to T-29 and T-35 pass. A6 is done and recorded |
| 4. Learn | `db.py`, `learn.py`, the three task tools, rule drafting, `.lacuna/learned-rules.json`, `lacuna learn list` and `forget` | T-30 to T-34, T-36 to T-39, T-44 to T-46 and T-52 to T-54 pass |
| 5. Carry over | `lacuna learn suggest`, outcomes, trust states, `lacuna learn export` | T-40 to T-43 and T-47 pass |
| 6. Promote | The A7 check as a script, and a short maintainer note on adding a rule to the built-in file | A7 runs on a sample rule and gives the right verdict for one rule that should pass and one that should fail |

Phase 1 adds two fields to each finding in `.lacuna/findings.json`. That is the only change this spec makes to that file. If the file’s `schema_version` is still `1.0` when phase 1 lands, leave it: the R-QPS v2 work owns that change.

**Stop rules**

| # | If this happens | Then |
| --- | --- | --- |
| S1 | At the end of phase 1, the median `lift` of level 5 files is below 1.0 | Stop. Report the numbers. Do not build phases 2 to 6 on a rating with no signal |
| S2 | A5 fails | Set `REACH_ENABLED` to false and carry on |
| S3 | A6 takes over 5 minutes | Fix the review screen before starting phase 4 |
| S4 | Of the first 20 agent labels in real use, more than half end `refuted` or `rejected` | Pause phase 5. Review the candidates step with Joe |
| S5 | Three releases after phase 6, no learned rule has passed A7 | Remove promotion from the user guide. Keep phases 1 to 5 |

**Out of order on purpose**

- The history scorer comes before the rating it measures, because E1 to E5 were all found by measuring.
- The review screen comes before the learning loop, because the loop depends on person confirmation.
- Promotion is last and may never be used. Learning inside one user’s repos is the dependable gain.

## 9. Open decisions

Four choices are Joe’s. Each has a default. Build to the default unless he changes it before the phase starts.

| # | Decision | Default | The other option | Needed by |
| --- | --- | --- | --- | --- |
| D1 | Does the one-screen review in 4.5 replace the earlier plan of six questions? | Yes | Keep six questions and show the full list only on request | Phase 3 |
| D2 | May an agent’s label that survived the challenge change scan results before a person confirms it? | Yes, raise only, shown as `model` | No effect until confirmed. Safer, but the loop gives nothing until someone opens the review | Phase 4 |
| D3 | Where does the database live? | `~/.lacuna/learnings.db`, or `$LACUNA_HOME` | The operating system’s app-data folder, which needs a new dependency | Phase 4 |
| D4 | Is a benchmark of 9 Django and FastAPI apps enough to ship on? | Yes, with pitfall P19 stated in the user guide | Add one Flask app and one non-web Python project before phase 1 ends | Phase 1 |

Anything not listed here is decided by this spec. If the builder finds a case the spec does not cover, the rule is: stop, write the case and two options into the spec folder, and ask. Do not pick silently.

## 10. Appendix

### 10.1 Database schema

Open every connection with `PRAGMA foreign_keys = ON`. Set `PRAGMA user_version = 1` when creating the file. All times are UTC in ISO 8601 form. `cites`, `candidates` and `body` hold JSON text.

```sql
CREATE TABLE label (
  id            INTEGER PRIMARY KEY,
  repo          TEXT NOT NULL,
  path          TEXT NOT NULL,
  blob          TEXT NOT NULL,
  level         INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5),
  reason        TEXT NOT NULL,
  cites         TEXT NOT NULL,
  source        TEXT NOT NULL CHECK (source IN ('agent', 'person')),
  state         TEXT NOT NULL CHECK (state IN
                  ('proposed', 'refuted', 'stands', 'confirmed', 'rejected')),
  refute_reason TEXT,
  created       TEXT NOT NULL,
  UNIQUE (repo, path, blob, source)
);

CREATE TABLE skip (
  repo    TEXT NOT NULL,
  path    TEXT NOT NULL,
  blob    TEXT NOT NULL,
  reason  TEXT NOT NULL CHECK (reason IN ('nothing distinctive', 'no change')),
  created TEXT NOT NULL,
  PRIMARY KEY (repo, path, blob)
);

CREATE TABLE task (
  id         TEXT PRIMARY KEY,
  repo       TEXT NOT NULL,
  path       TEXT NOT NULL,
  blob       TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('label', 'refute')),
  label_id   INTEGER REFERENCES label(id) ON DELETE CASCADE,
  candidates TEXT,
  issued     TEXT NOT NULL,
  closed     TEXT
);

CREATE TABLE rule (
  id           TEXT PRIMARY KEY,
  body         TEXT NOT NULL,
  scope        TEXT NOT NULL DEFAULT 'repo' CHECK (scope IN ('repo', 'mine')),
  state        TEXT NOT NULL DEFAULT 'trial'
                 CHECK (state IN ('trial', 'trusted', 'retired')),
  learned_repo TEXT NOT NULL,
  label_id     INTEGER REFERENCES label(id) ON DELETE SET NULL,
  created      TEXT NOT NULL
);

CREATE TABLE outcome (
  rule_id TEXT NOT NULL REFERENCES rule(id) ON DELETE CASCADE,
  repo    TEXT NOT NULL,
  path    TEXT NOT NULL,
  verdict TEXT NOT NULL CHECK (verdict IN ('unreviewed', 'accepted', 'overruled')),
  PRIMARY KEY (rule_id, repo, path)
);
```

- A task `id` is a random UUID. A task is open while `closed` is empty.
- A rule `id` must be unique in the database and in the repo’s learned rules file. Apply the clash rule from 4.7 against both.
- A person’s correction on the review screen is stored as a `label` row with `source` `person` and `state` `confirmed`.

### 10.2 Files this work adds or changes

| Path | Purpose | Committed |
| --- | --- | --- |
| `lacuna_mcp_server/impact/` | The nine modules in 4.10 | Yes |
| `lacuna_mcp_server/rules/impact_rules.json` | Built-in rules: `{"schema_version": "1.0", "rules": [...]}` | Yes |
| `tests/unit/test_impact_*.py` | The tests in 6.1 | Yes |
| `tests/benchmark/repos.json` | Benchmark repos: a list of `{"name", "url", "commit"}` | Yes |
| `tests/benchmark/baseline.json` | The baseline in 6.3 | Yes |
| `scripts/run_benchmark.sh` | Clones the pinned repos into a temporary folder and runs the gates | Yes |
| `.lacuna/impact.json` | In each user repo (4.5) | Yes, by the user |
| `.lacuna/learned-rules.json` | In each user repo (4.7) | Yes, by the user |
| `~/.lacuna/learnings.db` | Per user (4.8) | Never |

A user repo that ignores `.lacuna/` must use these three lines, in this order:

```
.lacuna/*
!.lacuna/impact.json
!.lacuna/learned-rules.json
```

Add `!.lacuna/baseline.json` if the repo uses a scan baseline.

### 10.3 Prototype scripts

These produced the evidence in section 2. They are rough, use fixed `/tmp` paths and regular expressions, and are for reference only. Do not copy them into the product.

| Handoff pack | Script | Shows |
| --- | --- | --- |
| `lacuna-impact-coverage` | `evidence/areas.py` | The area split in 4.2 |
| `lacuna-impact-coverage` | `evidence/rate.py` | The prototype rating rules |
| `lacuna-learning-loop` | `evidence/hist2.py` | The history scorer in 4.6, file level (E2, E3, E4) |
| `lacuna-learning-loop` | `evidence/hist.py` | The folder-level run (E1) |
| `lacuna-learning-loop` | `evidence/learn.py` | The rule replay (E5) |
| `lacuna-learning-loop` | `evidence/learnings.sql` | An earlier schema. Section 10.1 replaces it |
