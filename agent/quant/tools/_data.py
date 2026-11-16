"""Shared helpers for the Quant tools: windows, the as_of cut, aligned return panels, row shape.

Conventions (agreed for every Quant number):
- Prices are adjusted closes. Returns are simple daily returns.
- Nothing after as_of is read. as_of defaults to the last date in the snapshot.
- A window is calendar time back from the end date: 1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, max.
- Multi-asset math uses the days on which every named instrument traded.
- Annualisation uses 252 periods a year.
- VaR and CVaR are positive loss fractions of portfolio value.
- Portfolios are rebalanced to the stated weights every day.
- A window with a non-positive close is refused (front-month oil closed at -37.63 on
  20 April 2020; a return across it is meaningless).
- A series whose last price is more than STALE_DAYS before the window end is refused,
  so a multi-asset number never quietly ends early.
- A window in which a series has a hole longer than MAX_GAP_DAYS is refused: Yahoo's
  platinum and palladium futures miss about two months at a time in 2007-2009, and a
  "daily" return across the hole is months of moves.
- Rows on front-month futures or VIX carry `warnings`, which the answer must state.
- With QUANT_LIVE_FETCH=1 (off by default), missing days are fetched from Yahoo first
  and the rows that use them say so (tools/live.py).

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

from agent.quant.store.snapshot import read_manifest, read_prices, snapshot_dir
from agent.quant.tools import live
from agent.quant.universe_v2 import warnings_for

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
STALE_DAYS = 7
MAX_GAP_DAYS = 10


def prices(snapshot: Path | str | None = None) -> pd.DataFrame:
    path = _path(snapshot)
    file = path / "prices.parquet"
    overlays = live.overlay_key(path) if live.enabled() else ()
    return _cached(str(path), file.stat().st_mtime, overlays)


@lru_cache(maxsize=4)
def _cached(path: str, mtime: float, overlays: tuple) -> pd.DataFrame:
    base = read_prices(path)
    return live.combine(base, path) if overlays else base


def _path(snapshot) -> Path:
    return Path(snapshot) if snapshot is not None else snapshot_dir()


def fill_gaps(names, begin, stop, snapshot=None) -> None:
    """With live fetching on, fetch what this window needs and the snapshot lacks. Else nothing."""
    if live.enabled():
        live.ensure(list(names), pd.Timestamp(begin), pd.Timestamp(stop), prices(snapshot), _path(snapshot))


def last_complete_close() -> pd.Timestamp:
    """The last session that has closed: today after 6 pm New York, else yesterday."""
    from agent.quant.ingest.__main__ import _default_end

    return pd.Timestamp(_default_end()) - pd.Timedelta(days=1)


def snapshot_id(snapshot: Path | str | None = None) -> str:
    try:
        manifest = read_manifest(snapshot)
        return f"quant-snapshot@{manifest.get('extraction_date', 'unknown')}"
    except FileNotFoundError:
        return "quant-snapshot@unknown"


def end_date(as_of: date | str | None, snapshot=None) -> pd.Timestamp:
    last = prices(snapshot)["date"].max()
    if live.enabled():
        # Live fetching can fill the days after the snapshot, up to the last complete session.
        last = max(last, last_complete_close())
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
    names = list(dict.fromkeys(tickers))
    fill_gaps(names, begin, stop, snapshot)
    frame = prices(snapshot)
    known = set(frame["ticker"].unique())
    missing = [name for name in names if name not in known]
    if missing:
        raise ValueError(f"no prices in the snapshot for: {', '.join(missing)}")
    picked = frame.loc[frame["ticker"].isin(names) & (frame["date"] <= stop)]
    before = [name for name in names if name not in set(picked["ticker"])]
    if before:
        firsts = frame.loc[frame["ticker"].isin(before)].groupby("ticker")["date"].min()
        detail = ", ".join(f"{name} (first price {firsts[name].date()})" for name in before)
        raise ValueError(f"no prices on or before {stop.date()} for {detail}")
    stale = []
    for name, last in picked.groupby("ticker")["date"].max().items():
        if (stop - last).days > STALE_DAYS:
            stale.append(f"{name} (last price {last.date()})")
    if stale:
        raise ValueError(f"no recent prices for {', '.join(stale)}; the window ends {stop.date()}")
    holes = []
    for name, dates in picked.loc[picked["date"] >= begin].groupby("ticker")["date"]:
        gaps = dates.sort_values().diff().dt.days.fillna(0)
        if gaps.max() > MAX_GAP_DAYS:
            at = dates.sort_values().iloc[int(gaps.to_numpy().argmax())]
            holes.append(f"{name} ({int(gaps.max())} days to {at.date()})")
    if holes:
        raise ValueError(f"missing prices inside the window: {', '.join(holes)}. Choose a later window")
    wide = picked.pivot(index="date", columns="ticker", values="close").loc[:, names]
    wide = wide.loc[wide.index >= begin].dropna()
    check_positive(wide)
    if len(wide) < 3:
        raise ValueError(f"fewer than 3 common trading days for {', '.join(names)} in that window")
    return wide


def check_positive(wide: pd.DataFrame) -> None:
    bad = [f"{name} on {wide.index[(wide[name] <= 0).to_numpy()][0].date()}"
           for name in wide.columns if (wide[name] <= 0).any()]
    if bad:
        raise ValueError(
            f"non-positive close in the window: {', '.join(bad)}. Returns across it are meaningless; "
            "choose a window that avoids it or use the ETF (e.g. USO for WTI)"
        )


def returns(tickers, begin, stop, snapshot=None) -> pd.DataFrame:
    return closes(tickers, begin, stop, snapshot).pct_change().dropna()


def periods_per_year(tickers) -> int:
    return TRADING_DAYS


def check_weights(weights: dict) -> dict[str, float]:
    if not isinstance(weights, dict) or not weights:
        raise ValueError("weights are required, as {ticker: weight}. Do not assume them; report a user_input gap")
    clean = {str(k).strip(): float(v) for k, v in weights.items()}  # exact tickers: Universe v2 uses Gold, Brent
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
    names = list(extra.get("weights") or extra.get("pair") or [ticker])
    names += [extra[key] for key in ("factor", "benchmark") if extra.get(key)]
    notes = warnings_for(names)
    fetched = live.live_tickers(prices(snapshot), names, begin, stop) if live.enabled() else []
    if fetched:
        notes = notes + [f"{', '.join(fetched)}: {live.LIVE_WARNING}"]
        extra = {**extra, "live_fetch": True}
    if notes:
        extra = {**extra, "warnings": notes}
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
