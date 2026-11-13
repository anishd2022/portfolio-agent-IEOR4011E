"""The pilot universe is 20 companies, not the frozen S&P 500 list."""

from pathlib import Path

import pandas as pd
import pytest

from agent.universe import load_universe, lookup_ticker, universe_path

SNAPSHOT = "2026-11-10"


def _row(ticker: str, name: str, cik: str) -> dict:
    return {
        "ticker": ticker,
        "name": name,
        "asset_class": "equity",
        "cik": cik,
        "filing_tag": "10-K",
        "snapshot_date": SNAPSHOT,
    }


# Names and CIKs are the SEC ticker file, not a typed-in list.
# GOOG and GOOGL are one company. The other 19 tickers are one company each.
ROWS = [
    _row("AAPL", "Apple Inc.", "0000320193"),
    _row("AMZN", "AMAZON COM INC", "0001018724"),
    _row("BA", "BOEING CO", "0000012927"),
    _row("CAT", "CATERPILLAR INC", "0000018230"),
    _row("COST", "COSTCO WHOLESALE CORP /NEW", "0000909832"),
    _row("CSCO", "CISCO SYSTEMS, INC.", "0000858877"),
    _row("DIS", "Walt Disney Co", "0001744489"),
    _row("GOOG", "Alphabet Inc.", "0001652044"),
    _row("GOOGL", "Alphabet Inc.", "0001652044"),
    _row("HD", "HOME DEPOT, INC.", "0000354950"),
    _row("JNJ", "JOHNSON & JOHNSON", "0000200406"),
    _row("JPM", "JPMORGAN CHASE & CO", "0000019617"),
    _row("KO", "COCA COLA CO", "0000021344"),
    _row("MSFT", "MICROSOFT CORP", "0000789019"),
    _row("NKE", "NIKE, Inc.", "0000320187"),
    _row("NVDA", "NVIDIA CORP", "0001045810"),
    _row("PEP", "PEPSICO INC", "0000077476"),
    _row("PFE", "PFIZER INC", "0000078003"),
    _row("PG", "PROCTER & GAMBLE Co", "0000080424"),
    _row("UNH", "UNITEDHEALTH GROUP INC", "0000731766"),
    _row("WMT", "Walmart Inc.", "0000104169"),
]


def test_fixture_is_the_shared_universe_file():
    path = universe_path()
    assert path == Path(__file__).resolve().parents[2] / "data" / "universe.parquet"
    assert path.is_file()


def test_pilot_companies_keep_their_ciks():
    # The frozen S&P list adds the other filers. These 20 keep the CIKs from the pilot.
    universe = load_universe()
    got = universe.set_index("ticker")
    for row in ROWS:
        actual = got.loc[row["ticker"]]
        assert actual["cik"] == row["cik"]
        assert actual["name"] == row["name"]
        assert actual["filing_tag"] == "10-K"
        assert actual["asset_class"] == "equity"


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
