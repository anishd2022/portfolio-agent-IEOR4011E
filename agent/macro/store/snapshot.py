"""Macro snapshot storage.

The answering tools read this directory and never call FRED. observations.parquet
is long: one row per series and native-frequency observation date.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

OBSERVATION_COLUMNS = (
    "series",
    "date",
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
    frame = observations.loc[:, list(OBSERVATION_COLUMNS)].copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.tz_localize(None).dt.normalize()
    frame["value"] = pd.to_numeric(frame["value"])
    frame = frame.sort_values(["series", "date"]).reset_index(drop=True)
    if frame.duplicated(["series", "date"]).any():
        raise ValueError("macro snapshot has duplicate series/date rows")
    frame.to_parquet(path / "observations.parquet", index=False)
    (path / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str) + "\n"
    )


def read_observations(directory: Path | str | None = None) -> pd.DataFrame:
    frame = pd.read_parquet(_directory(directory) / "observations.parquet")
    missing = [column for column in OBSERVATION_COLUMNS if column not in frame]
    if missing:
        raise ValueError(f"macro snapshot is missing columns: {', '.join(missing)}")
    frame["series"] = frame["series"].astype("string")
    frame["source"] = frame["source"].astype("string")
    frame["name"] = frame["name"].astype("string")
    frame["frequency"] = frame["frequency"].astype("string")
    frame["units"] = frame["units"].astype("string")
    frame["date"] = pd.to_datetime(frame["date"])
    frame["value"] = pd.to_numeric(frame["value"])
    return frame


def read_manifest(directory: Path | str | None = None) -> dict:
    return json.loads((_directory(directory) / "manifest.json").read_text())


def _directory(directory: Path | str | None) -> Path:
    return Path(directory) if directory is not None else snapshot_dir()

