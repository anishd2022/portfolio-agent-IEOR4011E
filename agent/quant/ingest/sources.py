"""Price sources for the ingest job. Nothing here runs while an agent is answering."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from agent.quant.instruments import BY_TICKER


def fetch_yahoo(tickers: list[str], start: str, end: str | None = None) -> pd.DataFrame:
    """Split- and dividend-adjusted closes from Yahoo Finance, long format."""
    import yfinance as yf

    wide = yf.download(
        list(tickers), start=start, end=end, auto_adjust=True, progress=False, threads=True
    )["Close"]
    if isinstance(wide, pd.Series):
        wide = wide.to_frame(tickers[0])
    long = wide.rename_axis("date").reset_index().melt("date", var_name="ticker", value_name="close")
    long = long.dropna(subset=["close"])
    long["date"] = pd.to_datetime(long["date"]).dt.tz_localize(None).dt.normalize()
    long["source"] = "yahoo"
    missing = sorted(set(tickers) - set(long["ticker"]))
    if missing:
        print(f"yahoo returned nothing for: {', '.join(missing)}", flush=True)
    return long.loc[:, ["ticker", "date", "close", "source"]]


def read_bloomberg_csv(path: Path | str) -> pd.DataFrame:
    """A Bloomberg export: one date column, one column per instrument.

    Column headers may be our tickers (SPY) or Bloomberg tickers (SPY US Equity).
    Values should be a dividend-adjusted price or a total-return index; only the
    daily returns are used. Keep these files under data/quant/bloomberg/, which is
    gitignored, because the terminal licence bars redistribution.
    """
    raw = pd.read_csv(path)
    date_column = next((c for c in raw.columns if str(c).strip().lower() in {"date", "dates"}), raw.columns[0])
    by_bbg = {instrument.bbg.lower(): ticker for ticker, instrument in BY_TICKER.items()}
    rename = {}
    for column in raw.columns:
        if column == date_column:
            continue
        key = str(column).strip()
        rename[column] = by_bbg.get(key.lower(), key.split(" ")[0].upper())
    wide = raw.rename(columns=rename).rename(columns={date_column: "date"})
    wide["date"] = pd.to_datetime(wide["date"])
    long = wide.melt("date", var_name="ticker", value_name="close")
    long["close"] = pd.to_numeric(long["close"], errors="coerce")
    long = long.dropna(subset=["close"])
    long["source"] = "bloomberg"
    return long.loc[:, ["ticker", "date", "close", "source"]]
