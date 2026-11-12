"""Read and write the Quant price snapshot in data/quant/.

The tools read this directory. They do not call Yahoo or Bloomberg.
prices.parquet is long: one row per ticker and trading day.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

PRICE_COLUMNS = ("ticker", "date", "close", "ret", "source")


def snapshot_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "quant"


def write_snapshot(directory: Path | str, prices: pd.DataFrame, manifest: dict) -> None:
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    frame = prices.loc[:, list(PRICE_COLUMNS)].sort_values(["ticker", "date"]).reset_index(drop=True)
    frame.to_parquet(path / "prices.parquet", index=False)
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")


def read_prices(directory: Path | str | None = None) -> pd.DataFrame:
    frame = pd.read_parquet(_directory(directory) / "prices.parquet")
    missing = [column for column in PRICE_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"price snapshot is missing columns: {', '.join(missing)}")
    frame["ticker"] = frame["ticker"].astype("string")
    frame["source"] = frame["source"].astype("string")
    frame["date"] = pd.to_datetime(frame["date"])
    frame["close"] = pd.to_numeric(frame["close"])
    frame["ret"] = pd.to_numeric(frame["ret"])
    return frame


def read_manifest(directory: Path | str | None = None) -> dict:
    return json.loads((_directory(directory) / "manifest.json").read_text())


def _directory(directory: Path | str | None) -> Path:
    return Path(directory) if directory is not None else snapshot_dir()
