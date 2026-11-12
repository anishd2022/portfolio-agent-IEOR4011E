"""FRED network sources used only by the Macro ingest job.

`auto` prefers the official JSON API when `FRED_API_KEY` is present in the
environment or the repository's ignored `.env`. With no key it uses FRED's
public graph CSV endpoint. The answering agent imports none of this module.
"""

from __future__ import annotations

from io import StringIO
import json
import os
from pathlib import Path
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi
import pandas as pd

from agent.macro.catalog import SERIES, normalize_series

FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"
FRED_GRAPH_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TRANSPORTS = ("auto", "api", "csv")


def fetch_fred(
    series_ids: list[str],
    start: str,
    end: str | None = None,
    timeout: int = 30,
    *,
    transport: str = "auto",
    api_key: str | None = None,
) -> pd.DataFrame:
    """Fetch approved FRED series for snapshot construction.

    The API key is used only to authenticate the ingest request. It is never
    placed in returned rows or snapshot metadata.
    """

    mode = str(transport).strip().lower()
    if mode not in TRANSPORTS:
        raise ValueError(f"unknown FRED transport: {transport}. Use one of {', '.join(TRANSPORTS)}")
    key = (api_key if api_key is not None else load_fred_api_key()).strip()
    if mode == "api" and not key:
        raise RuntimeError(
            "FRED_API_KEY is required for --transport api. Put it in the repo's "
            "ignored .env file or export it in the shell."
        )
    selected = "api" if mode == "api" or (mode == "auto" and key) else "csv"

    frames = []
    for requested in series_ids:
        series = normalize_series(requested)
        if selected == "api":
            frame = _fetch_api(series, start, end, key, timeout)
            source = "FRED API"
        else:
            frame = _fetch_csv(series, start, end, timeout)
            source = "FRED graph CSV"
        meta = SERIES[series]
        frame["series"] = series
        frame["source"] = source
        frame["name"] = meta["name"]
        frame["frequency"] = meta["frequency"]
        frame["units"] = meta["units"]
        frames.append(
            frame.loc[
                :, ["series", "date", "value", "source", "name", "frequency", "units"]
            ]
        )
    if not frames:
        raise ValueError("at least one FRED series is required")
    return pd.concat(frames, ignore_index=True)


def load_fred_api_key(env_file: Path | str | None = None) -> str:
    """Read `FRED_API_KEY` without logging it or adding it to the environment."""

    existing = os.environ.get("FRED_API_KEY", "").strip()
    if existing:
        return existing
    path = Path(env_file) if env_file is not None else Path(__file__).resolve().parents[3] / ".env"
    if not path.is_file():
        return ""
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, raw = stripped.split("=", 1)
        if name.strip() == "FRED_API_KEY":
            return raw.strip().strip('"').strip("'")
    return ""


def _fetch_api(series: str, start: str, end: str | None, key: str, timeout: int) -> pd.DataFrame:
    params = {
        "series_id": series,
        "api_key": key,
        "file_type": "json",
        "observation_start": start,
        "sort_order": "asc",
        "limit": 100000,
    }
    if end:
        params["observation_end"] = end
    request = _request(FRED_API_URL, params)
    raw = _read(request, timeout, f"FRED API series {series}")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"FRED API series {series} returned invalid JSON") from exc
    if payload.get("error_code"):
        raise RuntimeError(
            f"FRED API series {series} failed: {payload.get('error_message', 'unknown API error')}"
        )
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise RuntimeError(f"FRED API series {series} returned no observations list")
    frame = pd.DataFrame(observations)
    if frame.empty or "date" not in frame or "value" not in frame:
        raise RuntimeError(f"FRED API series {series} returned no observations")
    return _clean(frame.loc[:, ["date", "value"]])


def _fetch_csv(series: str, start: str, end: str | None, timeout: int) -> pd.DataFrame:
    params = {"id": series, "cosd": start}
    if end:
        params["coed"] = end
    request = _request(FRED_GRAPH_URL, params)
    raw = _read(request, timeout, f"FRED CSV series {series}")
    frame = pd.read_csv(StringIO(raw))
    date_column = "observation_date" if "observation_date" in frame else frame.columns[0]
    value_column = series if series in frame else frame.columns[-1]
    return _clean(frame.rename(columns={date_column: "date", value_column: "value"}).loc[:, ["date", "value"]])


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    cleaned = frame.copy()
    cleaned["date"] = pd.to_datetime(cleaned["date"], errors="coerce")
    cleaned["value"] = pd.to_numeric(cleaned["value"], errors="coerce")
    return cleaned.dropna(subset=["date", "value"]).sort_values("date").reset_index(drop=True)


def _request(base: str, params: dict) -> Request:
    return Request(
        f"{base}?{urlencode(params)}",
        headers={
            "User-Agent": "IEOR4011-Macro-Agent/1.0",
            "Accept": "application/json,text/csv;q=0.9,*/*;q=0.8",
        },
    )


def _read(request: Request, timeout: int, label: str, attempts: int = 3) -> str:
    last_error: Exception | None = None
    context = ssl.create_default_context(cafile=certifi.where())
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout, context=context) as response:
                return response.read().decode("utf-8")
        except HTTPError as exc:
            message = _http_error_message(exc)
            raise RuntimeError(f"{label} returned HTTP {exc.code}: {message}") from exc
        except (TimeoutError, URLError, OSError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2**attempt)
    raise RuntimeError(
        f"{label} failed after {attempts} attempts: {last_error}. "
        "Check VPN, proxy, firewall, or try another network."
    ) from last_error


def _http_error_message(error: HTTPError) -> str:
    try:
        body = error.read().decode("utf-8", errors="replace")
        payload = json.loads(body)
        return str(payload.get("error_message") or payload.get("message") or error.reason)
    except (OSError, json.JSONDecodeError, AttributeError):
        return str(error.reason)
