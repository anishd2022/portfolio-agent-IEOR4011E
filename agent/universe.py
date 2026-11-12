"""Read the shared instrument list in data/universe.parquet."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

COLUMNS = (
    "ticker",
    "name",
    "asset_class",
    "cik",
    "filing_tag",
    "snapshot_date",
)

ASSET_CLASSES = frozenset({"equity", "commodity", "bond", "rate", "fx", "crypto"})
FILING_TAGS = frozenset({"10-K", "20-F", "40-F", "fund", "no-filing"})
FILER_TAGS = frozenset({"10-K", "20-F", "40-F"})


def universe_path() -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "universe.parquet"


def load_universe(path: Path | str | None = None) -> pd.DataFrame:
    source = Path(path) if path is not None else universe_path()
    frame = pd.read_parquet(source)
    missing = [column for column in COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"universe is missing columns: {', '.join(missing)}")

    frame = frame.loc[:, list(COLUMNS)].copy()
    for column in COLUMNS:
        frame[column] = frame[column].astype("string").str.strip()
        frame.loc[frame[column] == "", column] = pd.NA

    _check_rows(frame)
    return frame.reset_index(drop=True)


def lookup_ticker(universe: pd.DataFrame, ticker: str) -> pd.Series:
    if "ticker" not in universe.columns:
        raise ValueError("universe is missing columns: ticker")
    matches = universe.loc[universe["ticker"].astype("string") == ticker]
    if matches.empty:
        raise KeyError(ticker)
    if len(matches) > 1:
        raise ValueError(f"duplicate ticker: {ticker}")
    return matches.iloc[0]


def _check_rows(frame: pd.DataFrame) -> None:
    if frame.empty:
        return

    tickers = [_required_text(value, "ticker") for value in frame["ticker"]]
    if len(tickers) != len(set(tickers)):
        raise ValueError("universe has a duplicate ticker")

    for value in frame["name"]:
        _required_text(value, "name")

    classes = {_required_text(value, "asset_class") for value in frame["asset_class"]}
    bad_classes = sorted(value for value in classes if value not in ASSET_CLASSES)
    if bad_classes:
        raise ValueError(
            f"universe has an unknown asset class: {', '.join(bad_classes)}"
        )

    tags = [_required_text(value, "filing_tag") for value in frame["filing_tag"]]
    bad_tags = sorted({tag for tag in tags if tag not in FILING_TAGS})
    if bad_tags:
        raise ValueError(f"universe has an unknown filing tag: {', '.join(bad_tags)}")

    dates = {_required_text(value, "snapshot_date") for value in frame["snapshot_date"]}
    if len(dates) != 1:
        raise ValueError("universe must record one snapshot date")
    snapshot = dates.pop()
    try:
        datetime.strptime(snapshot, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(
            f"universe snapshot date must be YYYY-MM-DD, got {snapshot}"
        ) from exc

    for tag, cik in zip(tags, frame["cik"], strict=True):
        text = _optional_text(cik)
        if text is None:
            if tag in FILER_TAGS:
                raise ValueError(f"universe row tagged {tag} is missing a CIK")
            continue
        if len(text) != 10 or not text.isdigit():
            raise ValueError(f"universe CIK must be 10 digits, got {text}")


def _required_text(value: object, column: str) -> str:
    text = _optional_text(value)
    if text is None:
        raise ValueError(f"universe has a blank {column}")
    return text


def _optional_text(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "<na>", "none"}:
        return None
    return text
