"""The 10-K and 10-Q index for one company, read from the filing catalog."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from agent.fundamental.store.snapshot import read_filings
from agent.fundamental.tools.get_financials import _as_of
from agent.universe import load_universe, lookup_ticker


def list_filings(
    ticker: str,
    as_of: date | str | None = None,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
) -> pd.DataFrame:
    company = lookup_ticker(load_universe(universe), ticker)
    filings = read_filings(snapshot)
    rows = filings[filings["cik"] == company["cik"]].copy()
    rows["ticker"] = ticker
    if as_of is not None:
        rows = rows[rows["filing_date"] <= _as_of(as_of)]
    return rows.sort_values(["filing_date", "accession"]).reset_index(drop=True)
