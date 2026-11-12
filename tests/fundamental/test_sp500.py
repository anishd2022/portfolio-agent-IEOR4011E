"""The frozen S&P 500 list is data/sp500.csv, and those rows are in the shared universe."""

import csv
from pathlib import Path

from agent.universe import load_universe, lookup_ticker

CSV = Path(__file__).resolve().parents[2] / "data" / "sp500.csv"
SNAPSHOT = "2026-11-11"


def _rows() -> tuple[str, list[dict]]:
    text = CSV.read_text()
    body = [line for line in text.splitlines() if line and not line.startswith("#")]
    return text, list(csv.DictReader(body))


def test_csv_names_the_holdings_source():
    text, rows = _rows()
    assert "holdings-daily-us-en-spy.xlsx" in text
    assert "holdings_as_of: 2026-11-11" in text
    assert "0002115436" in text
    assert len(rows) == 503
    assert len({row["cik"] for row in rows}) == 500
    assert len({row["ticker"] for row in rows}) == 503


def test_every_filer_has_one_cik_and_the_universe_matches():
    _text, rows = _rows()
    universe = load_universe()
    assert set(universe["snapshot_date"]) == {SNAPSHOT}
    filers = universe.loc[universe["filing_tag"].isin(["10-K", "20-F", "40-F"])]
    assert set(filers["ticker"]) == {row["ticker"] for row in rows}
    by_ticker = universe.set_index("ticker")
    missing_annual = []
    for row in rows:
        assert row["filing_tag"] == "10-K"
        assert len(row["cik"]) == 10 and row["cik"].isdigit()
        actual = by_ticker.loc[row["ticker"]]
        assert actual["cik"] == row["cik"]
        assert actual["name"] == row["sec_title"]
        assert actual["filing_tag"] == "10-K"
        assert actual["asset_class"] == "equity"
        if row["annual_report"] == "none":
            missing_annual.append(row["ticker"])
        else:
            assert row["annual_report"] == "10-K"
    assert missing_annual == ["HONA", "VYLR"]


def test_exxon_is_the_operating_company():
    universe = load_universe()
    exxon = lookup_ticker(universe, "XOM")
    assert exxon["cik"] == "0000034088"
    assert exxon["name"] == "EXXON MOBIL CORP"
    assert exxon["filing_tag"] == "10-K"


def test_dual_class_tickers_share_a_cik():
    universe = load_universe()
    for left, right, cik in (
        ("GOOG", "GOOGL", "0001652044"),
        ("FOXA", "FOX", "0001754301"),
        ("NWSA", "NWS", "0001564708"),
    ):
        assert lookup_ticker(universe, left)["cik"] == cik
        assert lookup_ticker(universe, right)["cik"] == cik


def test_share_class_tickers_use_the_sec_symbol():
    tickers = set(load_universe()["ticker"])
    assert {"BRK-B", "BF-B"} <= tickers
    assert "BRK.B" not in tickers
    assert "BF.B" not in tickers
