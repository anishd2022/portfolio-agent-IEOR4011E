"""Record a typed hole without calling another subagent."""

from __future__ import annotations

KINDS = ("price", "macro_series", "portfolio_math", "filing", "user_input")


def report_gap(kind: str, name: str) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown gap: {kind}. Use one of {', '.join(KINDS)}")
    if not str(name).strip():
        raise ValueError("a gap needs a name")
    return {"kind": kind, "name": str(name).strip()}
