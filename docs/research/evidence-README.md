# Evidence scripts

Quick experiment scripts, kept so the numbers can be checked. All but `impact_draft.py` have fixed `/tmp` paths. None is product code. Rewrite them properly before adding any to the repo.

- **`backtest.py`** needs full clones of the ten projects under `/tmp/hist`. It ranks files at a past date and checks which ones got bug-fix commits in the next 18 months.
- **`false_positives.py`** compares "no test" findings with real coverage from `/tmp/<repo>.json`. The httpx coverage run had 51 failing tests in our sandbox, which had no internet. Fixing those could only raise coverage.
- **`pseudo_tested.py`** empties one Lacuna function at a time and runs the tests that cover it.
- **`impact_draft.py`** drafts impact levels from code: `python impact_draft.py REPO [--json]`. Works on any repo, no fixed paths.

Functions in Lacuna that can be emptied with no test failing:

- `scan.py`: `_finding_path`
- `tools/local_gate_auditor.py`: `_enclosing_function`
- `tools/gap_detector.py`: `_detect_weak_branch_coverage` (confirmed with the full suite)
- `tools/ci_auditor.py`: `_list_ci_findings`, `_get_ci_summary`
- `core_tools.py`: `_module_for`

**Fixed (LCN-12, 2026-12-30):** each of these six now has behaviour tests, and emptying any one of them fails its tests (checked by emptying each function in turn).

Backtest results, median AUC (0.50 is a coin flip):

| Signal | From mid-2024, 9 projects | From mid-2022, 8 projects |
|---|---|---|
| Lacuna today: no test with a matching name | 0.46 | 0.47 |
| Lines of code | 0.79 | 0.77 |
| Commits in the last 12 months | 0.78 | 0.75 |
| Earlier bug fixes | 0.67 | 0.62 |
| Branch count | 0.78 | 0.78 |
| Commits plus branches | 0.79 | 0.79 |
