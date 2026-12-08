"""Shared Macro tool helpers and row conventions."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from agent.macro.catalog import SERIES, normalize_series
from agent.macro.store.snapshot import read_manifest, read_observations, snapshot_dir

WINDOWS = {
    "1m": pd.DateOffset(months=1),
    "3m": pd.DateOffset(months=3),
    "6m": pd.DateOffset(months=6),
    "1y": pd.DateOffset(years=1),
    "3y": pd.DateOffset(years=3),
    "5y": pd.DateOffset(years=5),
    "10y": pd.DateOffset(years=10),
}


def observations(snapshot: Path | str | None = None) -> pd.DataFrame:
    path = Path(snapshot) if snapshot is not None else snapshot_dir()
    file = path / "observations.parquet"
    return _cached(str(path), file.stat().st_mtime)


@lru_cache(maxsize=4)
def _cached(path: str, mtime: float) -> pd.DataFrame:
    return read_observations(path)


def snapshot_id(snapshot: Path | str | None = None) -> str:
    try:
        manifest = read_manifest(snapshot)
        return f"macro-snapshot@{manifest.get('extraction_date', 'unknown')}"
    except FileNotFoundError:
        return "macro-snapshot@unknown"


def cutoff(as_of: date | str | None, snapshot=None) -> pd.Timestamp:
    frame = observations(snapshot)
    manifest = read_manifest(snapshot)
    retrieved = frame["retrieved_at"].max()
    last_retrieved = pd.Timestamp(retrieved).tz_localize(None).normalize()
    # The panel may have been successfully checked through a later date even if
    # no series had a new release. In that case, keep each row's original
    # retrieved_at while using the panel check date as the valid as-of horizon.
    checked = manifest.get("checked_through") or manifest.get("extraction_date")
    available_through = pd.Timestamp(checked or last_retrieved).normalize()
    return available_through if as_of is None else min(pd.Timestamp(str(as_of)), available_through)


def series_frame(series: str, as_of=None, snapshot=None) -> pd.DataFrame:
    name = normalize_series(series)
    frame = observations(snapshot)
    known = cutoff(as_of, snapshot)
    picked = frame.loc[
        (frame["series"] == name)
        & (frame["date"] <= known)
        & (frame["realtime_start"] <= known)
        & (frame["realtime_end"] >= known)
    ]
    if picked.empty:
        raise ValueError(
            f"no point-in-time observations in the Macro snapshot for {name} "
            f"available on or before {known.date()}"
        )
    return (
        picked.sort_values(["date", "realtime_start"])
        .drop_duplicates("date", keep="last")
        .reset_index(drop=True)
    )


def citation_point(row: pd.Series, series: str | None = None) -> dict:
    """Availability-aware evidence pointer for one selected vintage."""

    return {
        "series": series or str(row["series"]),
        "date": str(pd.Timestamp(row["date"]).date()),
        "observation_date": str(pd.Timestamp(row["observation_date"]).date()),
        "release_date": str(pd.Timestamp(row["release_date"]).date()),
        "realtime_start": str(pd.Timestamp(row["realtime_start"]).date()),
        "realtime_end": str(pd.Timestamp(row["realtime_end"]).date()),
        "retrieved_at": pd.Timestamp(row["retrieved_at"]).isoformat(),
        "availability_source": str(row["availability_source"]),
    }


def bounds(window: str | None, start: str | None, end: str | None, as_of, snapshot=None):
    stop = cutoff(as_of, snapshot)
    if end:
        stop = min(pd.Timestamp(end), stop)
    if start:
        begin = pd.Timestamp(start)
    else:
        name = (window or "1y").strip().lower()
        if name == "max":
            begin = pd.Timestamp("1900-01-01")
        elif name == "ytd":
            begin = pd.Timestamp(year=stop.year, month=1, day=1)
        elif name in WINDOWS:
            begin = stop - WINDOWS[name]
        else:
            raise ValueError(
                f"unknown window: {window}. Use one of 1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, max"
            )
    if begin > stop:
        raise ValueError("the window start is after its end")
    return begin, stop


def level_display(series: str, value: float | None) -> str | None:
    if value is None or not np.isfinite(value):
        return None
    units = SERIES[normalize_series(series)]["units"]
    if units == "percent":
        return f"{value:.2f}%"
    if units == "USD per barrel":
        return f"${value:,.2f}/bbl"
    return f"{value:,.2f}"


def change_display(value: float | None, units: str) -> str | None:
    if value is None or not np.isfinite(value):
        return None
    if units == "percent change":
        return f"{value * 100:.2f}%"
    if units == "percentage points":
        return f"{value:+.2f} percentage points"
    return f"{value:+,.2f} {units}"


def row(
    series: str,
    metric: str,
    value,
    display,
    units: str,
    begin,
    stop,
    n_obs: int,
    snapshot=None,
    *,
    calculation: str,
    citation_points: list[dict],
    **extra,
) -> dict:
    return {
        "kind": "macro",
        "ticker": series,
        "series": series,
        "metric": metric,
        "value": None
        if value is None or (isinstance(value, float) and not np.isfinite(value))
        else float(value),
        "display": display,
        "units": units,
        "start": str(pd.Timestamp(begin).date()),
        "end": str(pd.Timestamp(stop).date()),
        "n_obs": int(n_obs),
        "found": value is not None,
        "snapshot": snapshot_id(snapshot),
        "source": "FRED",
        "calculation": calculation,
        "citation_points": citation_points,
        **extra,
    }

