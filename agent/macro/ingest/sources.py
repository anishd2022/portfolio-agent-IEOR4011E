"""FRED network source used only by the Macro ingest job."""

from __future__ import annotations

from io import StringIO
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from agent.macro.catalog import SERIES, normalize_series

FRED_GRAPH_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def fetch_fred(
    series_ids: list[str], start: str, end: str | None = None, timeout: int = 30
) -> pd.DataFrame:
    frames = []
    for requested in series_ids:
        series = normalize_series(requested)
        params = {"id": series, "cosd": start}
        if end:
            params["coed"] = end
        request = Request(
            f"{FRED_GRAPH_URL}?{urlencode(params)}",
            headers={"User-Agent": "IEOR4011-Macro-Agent/1.0"},
        )
        raw = _read(request, timeout, series)
        frame = pd.read_csv(StringIO(raw), parse_dates=["observation_date"])
        value_column = series if series in frame else frame.columns[-1]
        frame = frame.rename(columns={"observation_date": "date", value_column: "value"})
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frame = frame.dropna(subset=["value"])
        meta = SERIES[series]
        frame["series"] = series
        frame["source"] = "FRED"
        frame["name"] = meta["name"]
        frame["frequency"] = meta["frequency"]
        frame["units"] = meta["units"]
        frames.append(frame.loc[:, ["series", "date", "value", "source", "name", "frequency", "units"]])
    if not frames:
        raise ValueError("at least one FRED series is required")
    return pd.concat(frames, ignore_index=True)


def _read(request: Request, timeout: int, series: str, attempts: int = 3) -> str:
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8")
        except (TimeoutError, URLError, OSError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2**attempt)
    raise RuntimeError(f"FRED {series} failed after {attempts} attempts: {last_error}") from last_error

