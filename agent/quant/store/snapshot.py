"""Read and write the Quant price snapshot in data/quant/.

The tools read this directory. They do not call Yahoo or Bloomberg.
prices.parquet is long: one row per ticker and trading day.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3

import pandas as pd

PRICE_COLUMNS = ("ticker", "date", "close", "ret", "source")


def snapshot_dir() -> Path:
    panel_root = os.environ.get("AGENT_DATA_PANEL_DIR", "").strip()
    if panel_root:
        return Path(panel_root) / "quant"
    return Path(__file__).resolve().parents[3] / "data" / "quant"


def write_snapshot(directory: Path | str, prices: pd.DataFrame, manifest: dict) -> None:
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    frame = prices.loc[:, list(PRICE_COLUMNS)].sort_values(["ticker", "date"]).reset_index(drop=True)
    frame.to_parquet(path / "prices.parquet", index=False)
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")


def read_prices(
    directory: Path | str | None = None, *, from_database: bool = True
) -> pd.DataFrame:
    path = _directory(directory)
    database = path.parent / "market_data.sqlite"
    frame = _read_database_prices(database) if from_database and database.is_file() else None
    if frame is None or frame.empty:
        frame = pd.read_parquet(path / "prices.parquet")
    missing = [column for column in PRICE_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"price snapshot is missing columns: {', '.join(missing)}")
    frame["ticker"] = frame["ticker"].astype("string")
    frame["source"] = frame["source"].astype("string")
    frame["date"] = pd.to_datetime(frame["date"])
    frame["close"] = pd.to_numeric(frame["close"])
    frame["ret"] = pd.to_numeric(frame["ret"])
    return frame


def _read_database_prices(database: Path) -> pd.DataFrame | None:
    """Read the latest captured version per ticker and market observation date."""
    try:
        with sqlite3.connect(database) as connection:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_price_versions'"
            ).fetchone()
            if not exists:
                return None
            return pd.read_sql_query(
                """SELECT ticker, observation_date AS date, close, ret, source
                   FROM (
                       SELECT *, ROW_NUMBER() OVER (
                           PARTITION BY ticker, observation_date
                           ORDER BY recorded_at DESC, record_hash DESC
                       ) AS version_rank
                       FROM quant_price_versions
                   ) WHERE version_rank = 1""",
                connection,
            )
    except sqlite3.Error:
        return None


def read_manifest(directory: Path | str | None = None) -> dict:
    return json.loads((_directory(directory) / "manifest.json").read_text())


def _directory(directory: Path | str | None) -> Path:
    return Path(directory) if directory is not None else snapshot_dir()
