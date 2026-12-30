"""Stable finding fingerprints for contract v1.0.

A fingerprint identifies a finding across runs even when unrelated findings
are added or line numbers move. It is the first 12 hex characters of
SHA-256 over (rule_id, repo-relative path, symbol or test name). Sequential
display IDs (TG-001, DC-001, CI-001) stay for humans; the fingerprint is
what baselines and compare_runs match on.

Architecture role: FindingStore calls compute_fingerprint() at creation
time, so every detector produces a fingerprint without knowing the hash
details. The scan exporter falls back to the same helper for old Finding
objects that were built without one.

See also: docs/architecture/master-spec.md section 9.3 (diffing between runs)
"""

from __future__ import annotations

import hashlib


def normalize_repo_path(path: str) -> str:
    """Return a stable repo-relative spelling of a path.

    Windows separators and a leading ``./`` are normalised so the same
    file produces the same fingerprint on every platform and whether a
    detector passed ``src/app.py`` or ``./src/app.py``.

    Args:
        path: Path as reported by a detector. Absolute paths are left
            as-is; callers with a repo root should make them relative
            before calling.

    Returns:
        Normalised path with forward slashes and no leading ``./``.
    """
    normalised = path.replace("\\", "/")
    while normalised.startswith("./"):
        normalised = normalised[2:]
    return normalised


def compute_fingerprint(rule_id: str, path: str, symbol: str = "") -> str:
    """Compute the 12-character fingerprint for one finding.

    The three parts are joined with a NUL separator so no combination of
    values can collide by concatenation (for example rule ``ab`` + path
    ``c`` versus rule ``a`` + path ``bc``). Line numbers are deliberately
    absent: an unrelated edit above the finding must not change it.

    Args:
        rule_id: Stable rule identifier (for example ``lacuna-unmapped-source``).
        path: Repo-relative file path the finding is about.
        symbol: Symbol or test name, or an empty string for file-level rules.

    Returns:
        First 12 lowercase hex characters of the SHA-256 digest.
    """
    payload = "\0".join((rule_id, normalize_repo_path(path), symbol))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
