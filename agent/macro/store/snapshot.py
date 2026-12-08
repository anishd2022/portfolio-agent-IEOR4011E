"""Macro snapshot storage.

The answering tools read this directory and never call FRED. The Parquet file
is vintage-aware: a series/observation date may have multiple rows, one for
each interval during which a value was available in FRED/ALFRED.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3

import pandas as pd

OBSERVATION_COLUMNS = (
    "series",
    "date",
    "observation_date",
    "release_date",
    "retrieved_at",
    "realtime_start",
    "realtime_end",
    "availability_source",
    "value",
    "source",
    "name",
    "frequency",
    "units",
)


def snapshot_dir() -> Path:
    panel_root = os.environ.get("AGENT_DATA_PANEL_DIR", "").strip()
    if panel_root:
        return Path(panel_root) / "macro"
    return Path(__file__).resolve().parents[3] / "data" / "macro"


def write_snapshot(
    directory: Path | str, observations: pd.DataFrame, manifest: dict
) -> None:
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    frame = _with_availability(observations, manifest)
    frame = frame.loc[:, list(OBSERVATION_COLUMNS)].copy()
    for column in ("date", "observation_date", "release_date", "realtime_start", "realtime_end"):
        frame[column] = pd.to_datetime(frame[column]).dt.tz_localize(None).dt.normalize()
    frame["retrieved_at"] = pd.to_datetime(frame["retrieved_at"], utc=True)
    frame["value"] = pd.to_numeric(frame["value"])
    frame = frame.sort_values(["series", "date", "realtime_start"]).reset_index(drop=True)
    if frame.duplicated(["series", "date", "realtime_start"]).any():
        raise ValueError("macro snapshot has duplicate series/date/realtime_start rows")
    if not (frame["date"] == frame["observation_date"]).all():
        raise ValueError("date and observation_date must match")
    if (frame["realtime_start"] > frame["realtime_end"]).any():
        raise ValueError("realtime_start must be on or before realtime_end")
    if (frame["release_date"] != frame["realtime_start"]).any():
        raise ValueError("release_date must equal the FRED/ALFRED vintage start")
    frame.to_parquet(path / "observations.parquet", index=False)
    (path / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str) + "\n"
    )


def read_observations(
    directory: Path | str | None = None, *, from_database: bool = True
) -> pd.DataFrame:
    path = _directory(directory)
    database = path.parent / "market_data.sqlite"
    frame = _read_database_observations(database) if from_database and database.is_file() else None
    read_from_database = frame is not None and not frame.empty
    if frame is None or frame.empty:
        frame = pd.read_parquet(path / "observations.parquet")
    manifest = read_manifest(path)
    frame = _with_availability(frame, manifest)
    if read_from_database:
        # Rebuild interval ends from the append-only vintage starts. The active
        # vintage remains valid through the last successful panel check, without
        # writing another DB version just to extend an unchanged interval.
        for column in ("date", "observation_date", "release_date", "realtime_start"):
            frame[column] = pd.to_datetime(frame[column])
        frame = frame.sort_values(["series", "date", "realtime_start"]).copy()
        next_start = frame.groupby(["series", "date"])["realtime_start"].shift(-1)
        checked_through = manifest.get("checked_through") or manifest.get("extraction_date")
        active_end = pd.Timestamp(checked_through or "1970-01-01")
        frame["realtime_end"] = (next_start - pd.Timedelta(days=1)).fillna(active_end)
    missing = [column for column in OBSERVATION_COLUMNS if column not in frame]
    if missing:
        raise ValueError(f"macro snapshot is missing columns: {', '.join(missing)}")
    frame["series"] = frame["series"].astype("string")
    frame["source"] = frame["source"].astype("string")
    frame["name"] = frame["name"].astype("string")
    frame["frequency"] = frame["frequency"].astype("string")
    frame["units"] = frame["units"].astype("string")
    frame["availability_source"] = frame["availability_source"].astype("string")
    for column in ("date", "observation_date", "release_date", "realtime_start", "realtime_end"):
        frame[column] = pd.to_datetime(frame[column])
    frame["retrieved_at"] = pd.to_datetime(frame["retrieved_at"], utc=True)
    frame["value"] = pd.to_numeric(frame["value"])
    return frame.loc[:, list(OBSERVATION_COLUMNS)]


def _read_database_observations(database: Path) -> pd.DataFrame | None:
    """Read the most recently captured value for each FRED vintage interval."""
    try:
        with sqlite3.connect(database) as connection:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='macro_observation_versions'"
            ).fetchone()
            if not exists:
                return None
            frame = pd.read_sql_query(
                """SELECT series, observation_date AS date, observation_date, release_date,
                          retrieved_at, realtime_start, realtime_end, availability_source,
                          value, source, name, frequency, units
                   FROM (
                       SELECT *, ROW_NUMBER() OVER (
                           PARTITION BY series, observation_date, realtime_start
                           ORDER BY recorded_at DESC, record_hash DESC
                       ) AS version_rank
                       FROM macro_observation_versions
                   ) WHERE version_rank = 1""",
                connection,
            )
            return frame
    except sqlite3.Error:
        return None


def read_manifest(directory: Path | str | None = None) -> dict:
    return json.loads((_directory(directory) / "manifest.json").read_text())


def _directory(directory: Path | str | None) -> Path:
    return Path(directory) if directory is not None else snapshot_dir()


def _with_availability(frame: pd.DataFrame, manifest: dict) -> pd.DataFrame:
    """Upgrade legacy/test rows conservatively while keeping the reader compatible."""

    upgraded = frame.copy()
    if "observation_date" not in upgraded:
        upgraded["observation_date"] = upgraded["date"]
    if "release_date" not in upgraded:
        upgraded["release_date"] = upgraded["observation_date"]
    if "realtime_start" not in upgraded:
        upgraded["realtime_start"] = upgraded["release_date"]
    if "realtime_end" not in upgraded:
        upgraded["realtime_end"] = manifest.get("extraction_date", "9999-12-31")
    if "retrieved_at" not in upgraded:
        extracted = manifest.get("retrieved_at") or manifest.get("extraction_date") or "1970-01-01"
        upgraded["retrieved_at"] = extracted
    if "availability_source" not in upgraded:
        upgraded["availability_source"] = "legacy_observation_date"
    return upgraded

