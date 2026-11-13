"""Read and write the fundamental snapshot.

The tools read this directory. They do not open the SEC JSON.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from agent.fundamental.schema import FACT_COLUMNS, FILING_COLUMNS


def snapshot_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "fundamentals"


def write_snapshot(
    directory: Path | str,
    filings: pd.DataFrame,
    facts: pd.DataFrame,
    manifest: dict,
) -> None:
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    filings.to_parquet(path / "filings.parquet", index=False)
    facts.to_parquet(path / "facts.parquet", index=False)
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def read_filings(directory: Path | str | None = None) -> pd.DataFrame:
    frame = pd.read_parquet(_directory(directory) / "filings.parquet")
    for column in FILING_COLUMNS:
        if column == "fiscal_year" or column not in frame.columns:
            continue
        frame[column] = frame[column].astype("string")
    if "fiscal_year" in frame.columns:
        frame["fiscal_year"] = frame["fiscal_year"].astype("Int64")
    return frame


def read_facts(directory: Path | str | None = None) -> pd.DataFrame:
    frame = pd.read_parquet(_directory(directory) / "facts.parquet")
    for column in FACT_COLUMNS:
        if column == "value" or column not in frame.columns:
            continue
        frame[column] = frame[column].astype("string")
    if "value" in frame.columns:
        frame["value"] = pd.to_numeric(frame["value"])
    return frame


def read_manifest(directory: Path | str | None = None) -> dict:
    return json.loads((_directory(directory) / "manifest.json").read_text(encoding="utf-8"))


def _directory(directory: Path | str | None) -> Path:
    return Path(directory) if directory is not None else snapshot_dir()
