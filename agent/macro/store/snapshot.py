"""Macro snapshot storage.

The answering tools read this directory and never call FRED. The Parquet file
is vintage-aware: a series/observation date may have multiple rows, one for
each interval during which a value was available in FRED/ALFRED.
"""

from __future__ import annotations

import json
from pathlib import Path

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


def read_observations(directory: Path | str | None = None) -> pd.DataFrame:
    frame = pd.read_parquet(_directory(directory) / "observations.parquet")
    frame = _with_availability(frame, read_manifest(directory))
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

