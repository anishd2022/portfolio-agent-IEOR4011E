"""A hole this agent does not own. The tool records it and does not fetch it."""

from __future__ import annotations

KINDS = ("price", "macro_series", "portfolio_math")


def report_gap(kind: str, name: str) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown gap: {kind}")
    if not str(name).strip():
        raise ValueError("a gap needs a name")
    return {"kind": kind, "name": str(name).strip()}
