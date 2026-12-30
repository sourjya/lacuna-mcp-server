# Tactiq folder: Lacuna

Created 2026-12-30 for the Lacuna scan, gate and hints work (FLT-217).

| Field | Value |
|-------|-------|
| Folder ID | `865481a1-771a-497a-8568-8cdf85059109` |
| Name | Lacuna |
| Alias prefix | LCN |
| Parent | Engineering (`00000000-0000-4000-b000-000000000001`) |
| Org | `00000000-0000-4000-a000-000000000001` |

## Tickets

- LCN-1: Part A — scan CLI, stable fingerprints, hints (child of FLT-217).

## Why

The build spec (`Lacuna_scan__gate_and_hints_build_spec.md`, 2026-12-30) found no
Lacuna ticket prefix in the repo docs. This folder gives Part A and the later
A4/A5 work a home under Engineering, and keeps the four threads (Lacuna,
Infrastructure, kiro-rails, app rollout) as separate children of the fleet
parent rather than cross-repo edits.
