"""Impact areas for R-QPS v2 ranking (LCN-10, ADR-001 decision 3).

`.lacuna/impact.json` says how much each area of the codebase matters
(impact 1 to 5). Nobody writes it by hand: `draft` proposes levels from
what the code does, `guided` asks a person to confirm them, and `upkeep`
reports areas that are new or no longer match. The ranking engine in
tools/ranking.py reads the file, or the in-memory draft when it is absent.
"""
