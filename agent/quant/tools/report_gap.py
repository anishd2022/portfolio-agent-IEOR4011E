"""A hole Quant does not own. The tool records it and does not fetch it.

filing: a figure from a 10-K/10-Q (EPS for a P/E). Fundamental owns it.
macro_series: a rate or economy series (the 10-year yield for a rate shock, a risk-free rate). Macro owns it.
user_input: something only the user can give, such as portfolio weights. The coordinator asks.
"""

from __future__ import annotations

KINDS = ("filing", "macro_series", "user_input")


def report_gap(kind: str, name: str) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown gap: {kind}. Use one of {', '.join(KINDS)}")
    if not str(name).strip():
        raise ValueError("a gap needs a name")
    return {"kind": kind, "name": str(name).strip()}
