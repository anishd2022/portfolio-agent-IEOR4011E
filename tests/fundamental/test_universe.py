"""The step-1 fixture is a few names, not the frozen S&P 500 list."""

from pathlib import Path

import pandas as pd
import pytest

from agent.universe import load_universe, lookup_ticker, universe_path

SNAPSHOT = "2026-11-10"

ROWS = [
    {
        "ticker": "AAPL",
        "name": "Apple Inc.",
        "asset_class": "equity",
        "cik": "0000320193",
        "filing_tag": "10-K",
        "snapshot_date": SNAPSHOT,
    },
    {
        "ticker": "CAT",
        "name": "CATERPILLAR INC",
        "asset_class": "equity",
        "cik": "0000018230",
        "filing_tag": "10-K",
        "snapshot_date": SNAPSHOT,
    },
    {
        "ticker": "GOOG",
        "name": "Alphabet Inc.",
        "asset_class": "equity",
        "cik": "0001652044",
        "filing_tag": "10-K",
        "snapshot_date": SNAPSHOT,
    },
    {
        "ticker": "GOOGL",
        "name": "Alphabet Inc.",
        "asset_class": "equity",
        "cik": "0001652044",
        "filing_tag": "10-K",
        "snapshot_date": SNAPSHOT,
    },
    {
        "ticker": "MSFT",
        "name": "MICROSOFT CORP",
        "asset_class": "equity",
        "cik": "0000789019",
        "filing_tag": "10-K",
        "snapshot_date": SNAPSHOT,
    },
]


def test_fixture_is_the_shared_universe_file():
    path = universe_path()
    assert path == Path(__file__).resolve().parents[2] / "data" / "universe.parquet"
    assert path.is_file()


def test_fixture_lists_a_few_names():
    universe = load_universe()
    expected = pd.DataFrame(ROWS).astype("string")
    pd.testing.assert_frame_equal(universe, expected)


def test_dual_share_classes_share_one_cik():
    universe = load_universe()
    goog = lookup_ticker(universe, "GOOG")
    googl = lookup_ticker(universe, "GOOGL")
    assert goog["cik"] == googl["cik"] == "0001652044"
    assert len(goog["cik"]) == 10


def test_unknown_ticker_is_missing():
    with pytest.raises(KeyError):
        lookup_ticker(load_universe(), "NOTREAL")


def _write(path: Path, rows: list[dict]) -> None:
    pd.DataFrame(rows).astype("string").to_parquet(path, index=False)


def test_missing_column_is_rejected(tmp_path: Path):
    path = tmp_path / "universe.parquet"
    pd.DataFrame({"ticker": ["AAPL"]}).to_parquet(path, index=False)
    with pytest.raises(ValueError, match="missing columns"):
        load_universe(path)


def test_duplicate_ticker_is_rejected(tmp_path: Path):
    path = tmp_path / "universe.parquet"
    _write(path, [ROWS[0], ROWS[0]])
    with pytest.raises(ValueError, match="duplicate ticker"):
        load_universe(path)


def test_filer_without_a_cik_is_rejected(tmp_path: Path):
    path = tmp_path / "universe.parquet"
    row = dict(ROWS[0])
    row["cik"] = None
    _write(path, [row])
    with pytest.raises(ValueError, match="missing a CIK"):
        load_universe(path)


def test_no_filing_may_omit_the_cik(tmp_path: Path):
    path = tmp_path / "universe.parquet"
    _write(
        path,
        [
            {
                "ticker": "EXAMPLE",
                "name": "Example with no filing",
                "asset_class": "commodity",
                "cik": None,
                "filing_tag": "no-filing",
                "snapshot_date": SNAPSHOT,
            }
        ],
    )
    universe = load_universe(path)
    assert universe.loc[0, "filing_tag"] == "no-filing"
    assert pd.isna(universe.loc[0, "cik"])


def test_unknown_filing_tag_is_rejected(tmp_path: Path):
    path = tmp_path / "universe.parquet"
    row = dict(ROWS[0])
    row["filing_tag"] = "8-K"
    _write(path, [row])
    with pytest.raises(ValueError, match="unknown filing tag"):
        load_universe(path)
