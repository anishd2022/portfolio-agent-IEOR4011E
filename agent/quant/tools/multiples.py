"""Multiples that need a price. The filing figure is supplied, never looked up here.

Fundamental returns EPS, book value per share, dividends per share, or shares
outstanding with a filing citation. The coordinator passes that figure in. If it is
missing, the model reports a filing gap and does not compute the multiple.
"""

from __future__ import annotations

from agent.quant.tools import _data as d
from agent.quant.tools.market import get_price

MULTIPLES = {
    "pe": ("per_share", "price / diluted EPS"),
    "pb": ("per_share", "price / book value per share"),
    "dividend_yield": ("per_share", "dividends per share / price"),
    "market_cap": ("shares", "price x shares outstanding"),
}


def compute_multiple(
    ticker: str,
    multiple: str,
    value: float | None = None,
    date: str | None = None,
    as_of=None,
    snapshot=None,
) -> list[dict]:
    key = multiple.strip().lower().replace("/", "").replace(" ", "_").replace("p_e", "pe").replace("p_b", "pb")
    if key not in MULTIPLES:
        raise ValueError(f"unknown multiple: {multiple}. Use one of {', '.join(MULTIPLES)}")
    kind, formula = MULTIPLES[key]
    if value is None:
        need = "shares outstanding" if kind == "shares" else "the per-share filing figure"
        raise ValueError(f"{key} needs {need} from Fundamental. Report a filing gap; do not supply it")
    price_row = get_price(ticker, date, as_of=as_of, snapshot=snapshot)[0]
    if not price_row["found"]:
        raise ValueError(f"no price for {ticker} on or before that date")
    price = price_row["value"]
    value = float(value)
    if key == "pe":
        result = price / value if value > 0 else None
    elif key == "pb":
        result = price / value if value > 0 else None
    elif key == "dividend_yield":
        result = value / price
    else:
        result = price * value
    display = d.pct(result) if key == "dividend_yield" else (f"${result:,.0f}" if key == "market_cap" and result else d.num(result))
    return [
        price_row,
        d.row("multiple", ticker, key, result, display, price_row["start"], price_row["end"], 1, snapshot,
              formula=formula, price=price, price_display=price_row["display"], input_value=value,
              input_source="supplied by the coordinator from a Fundamental result",
              note=None if result is not None else "not meaningful for a non-positive input"),
    ]
