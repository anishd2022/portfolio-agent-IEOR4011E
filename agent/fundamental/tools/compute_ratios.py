"""Accounting ratios from statement lines. No price goes in, so no market multiple comes out."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from agent.fundamental.store.snapshot import read_filings
from agent.fundamental.tools.get_financials import (
    ANNUAL_FORMS,
    QUARTER_FORMS,
    _as_of,
    _resolve_period,
    get_financials,
)
from agent.universe import load_universe, lookup_ticker

RATIOS = (
    "gross_margin",
    "operating_margin",
    "net_margin",
    "revenue_growth",
    "current_ratio",
    "debt_to_equity",
    "interest_coverage",
    "roe",
    "roa",
)

RESULT_COLUMNS = ("ticker", "ratio", "value", "found", "period_end", "form", "filing_date", "accession")
# Ratios built only from balance sheet lines cite that statement; the rest cite the income statement.
_BALANCE_RATIOS = ("current_ratio", "debt_to_equity")


def compute_ratios(
    ticker: str,
    period: str,
    ratio: str | None = None,
    as_of: date | str | None = None,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
) -> pd.DataFrame:
    if ratio is not None and _normalize(ratio) not in RATIOS:
        raise ValueError(f"compute_ratios cannot compute {ratio}")
    as_of_text = _as_of(as_of)
    company = lookup_ticker(load_universe(universe), ticker)
    filings = read_filings(snapshot)
    income = get_financials(
        ticker, "income", period, as_of=as_of_text, snapshot=snapshot, universe=universe
    )
    balance = get_financials(
        ticker,
        "balance_sheet",
        period,
        as_of=as_of_text,
        snapshot=snapshot,
        universe=universe,
    )
    prior_name = _previous_period(filings, company["cik"], period, as_of_text)
    prior_revenue = None
    if prior_name is not None:
        prior = get_financials(
            ticker,
            "income",
            prior_name,
            as_of=as_of_text,
            snapshot=snapshot,
            universe=universe,
        )
        prior_revenue = _amount(prior, "revenue")

    revenue = _amount(income, "revenue")
    cost = _amount(income, "cost_of_revenue")
    operating = _amount(income, "operating_income")
    net_income = _amount(income, "net_income")
    interest = _amount(income, "interest_expense")
    assets = _amount(balance, "total_assets")
    equity = _amount(balance, "stockholders_equity")
    debt = _amount(balance, "total_debt")
    current_assets = _amount(balance, "current_assets")
    current_liabilities = _amount(balance, "current_liabilities")
    values = {
        "gross_margin": _divide(_subtract(revenue, cost), revenue),
        "operating_margin": _divide(operating, revenue),
        "net_margin": _divide(net_income, revenue),
        "revenue_growth": _divide(_subtract(revenue, prior_revenue), prior_revenue),
        "current_ratio": _divide(current_assets, current_liabilities),
        "debt_to_equity": _divide(debt, equity),
        "interest_coverage": _divide(operating, interest),
        "roe": _divide(net_income, equity),
        "roa": _divide(net_income, assets),
    }
    period_end = income.iloc[0]["period_end"] if not income.empty else pd.NA
    sources = {"income": _source(income), "balance": _source(balance)}
    frame = pd.DataFrame(
        [
            {
                "ticker": ticker,
                "ratio": name,
                "value": value if value is not None else pd.NA,
                "found": value is not None,
                "period_end": period_end,
                **(sources["balance" if name in _BALANCE_RATIOS else "income"] if value is not None else _NO_SOURCE),
            }
            for name, value in values.items()
        ],
        columns=list(RESULT_COLUMNS),
    )
    if ratio is None:
        return frame
    return frame.loc[frame["ratio"] == _normalize(ratio)].reset_index(drop=True)


def _previous_period(
    filings: pd.DataFrame, cik: str, period: str, as_of: str
) -> str | None:
    resolved = _resolve_period(filings, cik, period, as_of)
    if resolved is None:
        return None
    period_end, kind = resolved
    forms = ANNUAL_FORMS if kind == "annual" else QUARTER_FORMS
    rows = filings[
        (filings["cik"] == cik)
        & (filings["period_of_report"] == period_end)
        & (filings["filing_date"] <= as_of)
        & filings["form"].isin(forms)
    ]
    if rows.empty:
        return None
    current = rows.sort_values("filing_date").iloc[-1]
    if pd.isna(current["fiscal_year"]):
        return None
    year = int(current["fiscal_year"]) - 1
    if kind == "annual":
        return f"fy{year}"
    quarter = str(current["fiscal_period"]).lower()
    if not quarter.startswith("q"):
        return None
    return f"fy{year}{quarter}"


_NO_SOURCE = {"form": pd.NA, "filing_date": pd.NA, "accession": pd.NA}


def _source(frame: pd.DataFrame) -> dict:
    """The filing the statement lines came from, so a ratio can be cited like a line."""
    found = frame.loc[frame["found"].astype(bool)] if not frame.empty else frame
    if found.empty:
        return dict(_NO_SOURCE)
    row = found.iloc[0]
    return {"form": row["form"], "filing_date": row["filing_date"], "accession": row["accession"]}


def _amount(frame: pd.DataFrame, concept: str) -> float | None:
    rows = frame.loc[frame["concept"] == concept]
    if rows.empty:
        return None
    row = rows.iloc[0]
    if not bool(row["found"]) or pd.isna(row["value"]):
        return None
    return float(row["value"])


def _subtract(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return left - right


def _divide(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _normalize(ratio: str) -> str:
    return ratio.strip().lower().replace(" ", "_").replace("-", "_")
