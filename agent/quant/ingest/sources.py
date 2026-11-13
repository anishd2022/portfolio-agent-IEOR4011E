"""Price sources for the ingest job. Nothing here runs while an agent is answering."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from agent.quant.instruments import BY_TICKER
from agent.quant.universe_v2 import BY_BBG, YAHOO_SYMBOL


def fetch_yahoo(
    tickers: list[str],
    start: str,
    end: str | None = None,
    *,
    symbols: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Split- and dividend-adjusted closes from Yahoo Finance, long format.

    `symbols` maps our ticker to the Yahoo download symbol when they differ
    (CL=F for WTI, EURUSD=X for EURUSD, ^VIX for VIX). Defaults include the
    Universe v2 map.
    """
    import yfinance as yf

    lookup = {**YAHOO_SYMBOL, **(symbols or {})}
    download = []
    our_for = {}
    for ticker in tickers:
        yahoo = lookup.get(ticker, ticker)
        download.append(yahoo)
        our_for[yahoo] = ticker

    wide = yf.download(
        list(download), start=start, end=end, auto_adjust=True, progress=False, threads=True
    )["Close"]
    if isinstance(wide, pd.Series):
        wide = wide.to_frame(download[0])
    long = wide.rename_axis("date").reset_index().melt("date", var_name="yahoo", value_name="close")
    long = long.dropna(subset=["close"])
    long["ticker"] = long["yahoo"].map(lambda name: our_for.get(str(name), str(name)))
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
    by_bbg.update({bbg: asset.ticker for bbg, asset in BY_BBG.items()})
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


def read_bloomberg_xlsx(path: Path | str, sheet: str = "All Assets") -> pd.DataFrame:
    """Parse the team tracker All Assets sheet into long prices.

    Layout: each instrument is a Date | PX_LAST pair. Row 5 holds Bloomberg
    tickers next to a 'Ticker' label. Data starts at row 11. Broken BDH cells
    (#NAME?) are skipped. Keep the workbook under data/quant/bloomberg/.
    """
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    if sheet not in workbook.sheetnames:
        workbook.close()
        raise ValueError(f"sheet {sheet!r} not in {path}; have {workbook.sheetnames}")
    rows = list(workbook[sheet].iter_rows(values_only=True))
    workbook.close()
    if len(rows) < 12:
        raise ValueError(f"{path} sheet {sheet!r} is too short to be an All Assets export")

    ticker_row = rows[4]
    pieces = []
    for index, value in enumerate(ticker_row):
        if value != "Ticker":
            continue
        bbg = ticker_row[index + 1] if index + 1 < len(ticker_row) else None
        if not bbg:
            continue
        asset = BY_BBG.get(str(bbg).strip().lower())
        ticker = asset.ticker if asset is not None else str(bbg).split(" ")[0].upper()
        dates = []
        closes = []
        for row in rows[10:]:
            day = row[index] if index < len(row) else None
            price = row[index + 1] if index + 1 < len(row) else None
            if not isinstance(day, datetime) or not isinstance(price, (int, float)):
                continue
            dates.append(day)
            closes.append(float(price))
        if not dates:
            continue
        pieces.append(
            pd.DataFrame(
                {
                    "ticker": ticker,
                    "date": pd.to_datetime(dates),
                    "close": closes,
                    "source": "bloomberg",
                }
            )
        )
    if not pieces:
        raise ValueError(f"no Bloomberg price blocks found in {path} sheet {sheet!r}")
    return pd.concat(pieces, ignore_index=True).loc[:, ["ticker", "date", "close", "source"]]
