"""A hole in the answer. The tool records it and does not fetch it.

price, macro_series, portfolio_math: data another agent owns.
user_input: something only the user can give, such as which companies or
which period. The coordinator asks.
not_disclosed: the company's filings do not report it, such as unit
shipments. Nobody can fetch it.
"""

from __future__ import annotations

KINDS = ("price", "macro_series", "portfolio_math", "user_input", "not_disclosed")


def report_gap(kind: str, name: str) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown gap: {kind}. Use one of {', '.join(KINDS)}")
    if not str(name).strip():
        raise ValueError("a gap needs a name")
    return {"kind": kind, "name": str(name).strip()}
