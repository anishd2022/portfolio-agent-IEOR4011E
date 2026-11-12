"""Shared helpers for the Quant tools: windows, the as_of cut, aligned return panels, row shape.

Conventions (agreed for every Quant number):
- Prices are adjusted closes. Returns are simple daily returns.
- Nothing after as_of is read. as_of defaults to the last date in the snapshot.
- A window is calendar time back from the end date: 1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, max.
- Multi-asset math uses the days on which every named instrument traded.
- Annualisation uses 252 periods a year, or 365 for crypto on its own calendar.
- VaR and CVaR are positive loss fractions of portfolio value.
- Portfolios are rebalanced to the stated weights every day.

Every tool returns a list of rows with the same keys, so the validator and the
independent verifier can read any of them. Each row carries `display`, the value
formatted for text: the loop keeps a number in the model's answer only when it
appears in a tool return, so the model must quote `display`.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from agent.quant.instruments import BY_TICKER
from agent.quant.store.snapshot import read_manifest, read_prices, snapshot_dir

WINDOWS = {
    "1m": pd.DateOffset(months=1),
    "3m": pd.DateOffset(months=3),
    "6m": pd.DateOffset(months=6),
    "1y": pd.DateOffset(years=1),
    "3y": pd.DateOffset(years=3),
    "5y": pd.DateOffset(years=5),
    "10y": pd.DateOffset(years=10),
}
TRADING_DAYS = 252
CRYPTO_DAYS = 365


def prices(snapshot: Path | str | None = None) -> pd.DataFrame:
    path = Path(snapshot) if snapshot is not None else snapshot_dir()
    file = path / "prices.parquet"
    return _cached(str(path), file.stat().st_mtime)


@lru_cache(maxsize=4)
def _cached(path: str, mtime: float) -> pd.DataFrame:
    return read_prices(path)


def snapshot_id(snapshot: Path | str | None = None) -> str:
    try:
        manifest = read_manifest(snapshot)
        return f"quant-snapshot@{manifest.get('extraction_date', 'unknown')}"
    except FileNotFoundError:
        return "quant-snapshot@unknown"


def end_date(as_of: date | str | None, snapshot=None) -> pd.Timestamp:
    last = prices(snapshot)["date"].max()
    if as_of is None:
        return last
    cut = pd.Timestamp(str(as_of))
    return min(cut, last)


def window_bounds(window: str | None, start: str | None, end: str | None, as_of, snapshot=None):
    """Resolve (start, end) timestamps. Explicit start/end win over a named window."""
    stop = end_date(as_of, snapshot)
    if end:
        stop = min(pd.Timestamp(end), stop)
    if start:
        begin = pd.Timestamp(start)
    else:
        name = (window or "1y").strip().lower()
        if name == "max":
            begin = pd.Timestamp("1900-01-01")
        elif name == "ytd":
            begin = pd.Timestamp(year=stop.year, month=1, day=1) - pd.Timedelta(days=1)
        elif name in WINDOWS:
            begin = stop - WINDOWS[name]
        else:
            raise ValueError(f"unknown window: {window}. Use one of 1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, max")
    if begin >= stop:
        raise ValueError("the window start is not before its end")
    return begin, stop


def closes(tickers, begin, stop, snapshot=None) -> pd.DataFrame:
    """Wide closes for the tickers, on the days all of them traded, from begin to stop inclusive."""
    frame = prices(snapshot)
    names = list(dict.fromkeys(tickers))
    known = set(frame["ticker"].unique())
    missing = [name for name in names if name not in known]
    if missing:
        raise ValueError(f"no prices in the snapshot for: {', '.join(missing)}")
    picked = frame.loc[frame["ticker"].isin(names) & (frame["date"] <= stop)]
    wide = picked.pivot(index="date", columns="ticker", values="close").loc[:, names]
    wide = wide.loc[wide.index >= begin].dropna()
    if len(wide) < 3:
        raise ValueError(f"fewer than 3 common trading days for {', '.join(names)} in that window")
    return wide


def returns(tickers, begin, stop, snapshot=None) -> pd.DataFrame:
    return closes(tickers, begin, stop, snapshot).pct_change().dropna()


def periods_per_year(tickers) -> int:
    names = list(tickers)
    if names and all(BY_TICKER.get(name) is not None and BY_TICKER[name].asset_class == "crypto" for name in names):
        return CRYPTO_DAYS
    return TRADING_DAYS


def check_weights(weights: dict) -> dict[str, float]:
    if not isinstance(weights, dict) or not weights:
        raise ValueError("weights are required, as {ticker: weight}. Do not assume them; report a user_input gap")
    clean = {str(k).strip().upper(): float(v) for k, v in weights.items()}
    total = sum(clean.values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"weights sum to {total:.6g}, not 1. Ask for weights that sum to 1")
    return clean


def pct(value: float | None, digits: int = 2) -> str | None:
    if value is None or not np.isfinite(value):
        return None
    return f"{value * 100:.{digits}f}%"


def num(value: float | None, digits: int = 2) -> str | None:
    if value is None or not np.isfinite(value):
        return None
    return f"{value:,.{digits}f}"


def weights_display(weights: dict[str, float]) -> str:
    return ", ".join(f"{name} {weight * 100:g}%" for name, weight in weights.items())


def row(kind: str, ticker: str, metric: str, value, display, begin, stop, n_obs: int, snapshot=None, **extra) -> dict:
    return {
        "kind": kind,
        "ticker": ticker,
        "metric": metric,
        "value": None if value is None or (isinstance(value, float) and not np.isfinite(value)) else float(value),
        "display": display,
        "start": str(pd.Timestamp(begin).date()),
        "end": str(pd.Timestamp(stop).date()),
        "n_obs": int(n_obs),
        "found": value is not None,
        "snapshot": snapshot_id(snapshot),
        **extra,
    }
