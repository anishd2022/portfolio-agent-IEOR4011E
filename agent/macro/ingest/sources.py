"""FRED network sources used only by the Macro ingest job.

`auto` prefers the official JSON API when `FRED_API_KEY` is present in the
environment or the repository's ignored `.env`. With no key it uses FRED's
public graph CSV endpoint. The answering agent imports none of this module.
"""

from __future__ import annotations

from datetime import datetime, timezone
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
FRED_VINTAGE_URL = "https://api.stlouisfed.org/fred/series/vintagedates"
FRED_GRAPH_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TRANSPORTS = ("auto", "api", "csv")
# Keep output_type=3 response payloads bounded. Large batches of daily
# vintages (e.g., DFF/SOFR) can otherwise produce multi-megabyte responses and
# stall or time out on otherwise healthy connections.
DEFAULT_VINTAGE_BATCH_SIZE = 25


def fetch_fred(
    series_ids: list[str],
    start: str,
    end: str | None = None,
    timeout: int = 30,
    *,
    transport: str = "auto",
    api_key: str | None = None,
    vintage_batch_size: int = DEFAULT_VINTAGE_BATCH_SIZE,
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
    if not isinstance(vintage_batch_size, int) or vintage_batch_size < 1:
        raise ValueError("vintage_batch_size must be a positive integer")

    retrieved_at = datetime.now(timezone.utc)
    availability_cutoff = end or retrieved_at.date().isoformat()
    frames = []
    for requested in series_ids:
        series = normalize_series(requested)
        if selected == "api":
            frame = _fetch_api(
                series, start, availability_cutoff, key, timeout,
                vintage_batch_size=vintage_batch_size,
            )
            source = "FRED API"
            availability_source = "FRED/ALFRED vintage interval"
        else:
            frame = _fetch_csv(series, start, end, timeout)
            source = "FRED graph CSV"
            frame["realtime_start"] = availability_cutoff
            frame["realtime_end"] = availability_cutoff
            availability_source = "snapshot retrieval fallback"
        meta = SERIES[series]
        frame["observation_date"] = frame["date"]
        frame["release_date"] = frame["realtime_start"]
        frame["retrieved_at"] = retrieved_at
        frame["availability_source"] = availability_source
        frame["series"] = series
        frame["source"] = source
        frame["name"] = meta["name"]
        frame["frequency"] = meta["frequency"]
        frame["units"] = meta["units"]
        frames.append(
            frame.loc[
                :,
                [
                    "series", "date", "observation_date", "release_date",
                    "retrieved_at", "realtime_start", "realtime_end",
                    "availability_source", "value", "source", "name",
                    "frequency", "units",
                ],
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


def _fetch_api(
    series: str,
    start: str,
    end: str | None,
    key: str,
    timeout: int,
    *,
    vintage_batch_size: int = DEFAULT_VINTAGE_BATCH_SIZE,
) -> pd.DataFrame:
    return fetch_fred_vintage_window(
        series,
        observation_start=start,
        observation_end=end,
        vintage_start=start,
        vintage_end=end,
        key=key,
        timeout=timeout,
        vintage_batch_size=vintage_batch_size,
    )


def fetch_fred_vintage_window(
    series: str,
    *,
    observation_start: str,
    observation_end: str,
    vintage_start: str,
    vintage_end: str,
    key: str | None = None,
    timeout: int = 30,
    vintage_batch_size: int = DEFAULT_VINTAGE_BATCH_SIZE,
) -> pd.DataFrame:
    """Fetch full observation history as known during one bounded vintage window.

    Chunking vintage time while preserving the full observation range is
    necessary to retain later revisions to older observations.
    """

    if vintage_batch_size < 1:
        raise ValueError("vintage_batch_size must be a positive integer")
    api_key = (key if key is not None else load_fred_api_key()).strip()
    if not api_key:
        raise RuntimeError("FRED_API_KEY is required for point-in-time API ingestion")
    series = normalize_series(series)
    vintages = _fetch_vintage_dates(series, vintage_start, vintage_end, api_key, timeout)
    records = []
    for offset in range(0, len(vintages), vintage_batch_size):
        batch = vintages[offset : offset + vintage_batch_size]
        records.extend(
            _fetch_vintage_batch(
                series, observation_start, observation_end, batch, api_key, timeout
            )
        )
    if not records:
        return pd.DataFrame(columns=["date", "value", "realtime_start", "realtime_end"])
    frame = _clean(pd.DataFrame(records)).drop_duplicates(["date", "realtime_start"], keep="last")
    frame["realtime_start"] = pd.to_datetime(frame["realtime_start"], errors="coerce")
    frame = frame.dropna(subset=["realtime_start"])
    frame = frame.sort_values(["date", "realtime_start"]).reset_index(drop=True)
    next_start = frame.groupby("date")["realtime_start"].shift(-1)
    frame["realtime_end"] = next_start - pd.Timedelta(days=1)
    frame["realtime_end"] = frame["realtime_end"].fillna(pd.Timestamp(vintage_end))
    return frame


def fetch_fred_as_of_snapshot(
    series: str,
    *,
    observation_start: str,
    observation_end: str,
    as_of: str,
    key: str | None = None,
    timeout: int = 30,
) -> pd.DataFrame:
    """Fetch one series exactly as known on an arbitrary as-of date.

    This uses the observations endpoint directly, so a date with no new release
    does not depend on the vintage-dates endpoint returning a non-empty list.
    Rows are intended for comparison with the saved latest values; callers must
    not treat ``as_of`` as the actual publication date of every value.
    """

    api_key = (key if key is not None else load_fred_api_key()).strip()
    if not api_key:
        raise RuntimeError("FRED_API_KEY is required for point-in-time API ingestion")
    series = normalize_series(series)
    vintage = pd.Timestamp(as_of).strftime("%Y%m%d")
    params = {
        "series_id": series,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": observation_start,
        "observation_end": observation_end,
        "vintage_dates": as_of,
        "output_type": 2,
        "sort_order": "asc",
        "limit": 100000,
    }
    label = f"FRED as-of observations {series}"
    raw = _read(_request(FRED_API_URL, params), timeout, label)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{label} returned invalid JSON") from exc
    if payload.get("error_code"):
        raise RuntimeError(f"{label} failed: {payload.get('error_message', 'unknown API error')}")
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise RuntimeError(f"{label} returned no observations list")
    value_column = f"{series}_{vintage}"
    records = [
        {"date": item.get("date"), "value": item.get(value_column)}
        for item in observations
        if item.get(value_column) not in (None, "", ".")
    ]
    return _clean(pd.DataFrame(records, columns=["date", "value"]))


def _fetch_vintage_dates(
    series: str, start: str, end: str | None, key: str, timeout: int
) -> list[str]:
    params = {
        "series_id": series,
        "api_key": key,
        "file_type": "json",
        "realtime_start": start,
        "realtime_end": end,
        "sort_order": "asc",
        "limit": 10000,
    }
    raw = _read(_request(FRED_VINTAGE_URL, params), timeout, f"FRED vintage dates {series}")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"FRED vintage dates {series} returned invalid JSON") from exc
    if payload.get("error_code"):
        raise RuntimeError(
            f"FRED vintage dates {series} failed: {payload.get('error_message', 'unknown API error')}"
        )
    dates = payload.get("vintage_dates")
    if not isinstance(dates, list) or not dates:
        raise RuntimeError(f"FRED vintage dates {series} returned no dates")
    return [str(value) for value in dates]


def _fetch_vintage_batch(
    series: str, start: str, end: str | None, vintages: list[str], key: str, timeout: int
) -> list[dict]:
    params = {
        "series_id": series, "api_key": key, "file_type": "json",
        "observation_start": start, "observation_end": end,
        "vintage_dates": ",".join(vintages), "output_type": 3,
        "sort_order": "asc", "limit": 100000,
    }
    label = f"FRED vintage observations {series}"
    raw = _read(_request(FRED_API_URL, params), timeout, label)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{label} returned invalid JSON") from exc
    if payload.get("error_code"):
        raise RuntimeError(f"{label} failed: {payload.get('error_message', 'unknown API error')}")
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise RuntimeError(f"{label} returned no observations list")
    records = []
    for observation in observations:
        observed = observation.get("date")
        for vintage in vintages:
            value = observation.get(f"{series}_{vintage.replace('-', '')}")
            if value not in (None, "", "."):
                records.append({"date": observed, "value": value, "realtime_start": vintage})
    return records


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


def _read(request: Request, timeout: int, label: str, attempts: int = 5) -> str:
    last_error: Exception | None = None
    context = ssl.create_default_context(cafile=certifi.where())
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout, context=context) as response:
                return response.read().decode("utf-8")
        except HTTPError as exc:
            if exc.code == 429:
                last_error = exc
                if attempt + 1 < attempts:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        delay = float(retry_after) if retry_after else 10 * (2**attempt)
                    except ValueError:
                        delay = 10 * (2**attempt)
                    time.sleep(delay)
                    continue
                raise RuntimeError(
                    f"{label} exceeded the FRED API rate limit after {attempts} attempts"
                ) from exc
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
