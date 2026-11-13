"""The snapshot round-trips, Bloomberg history splices onto Yahoo on returns, and the seam check works."""

import numpy as np
import pandas as pd
import pytest

from agent.quant.ingest.sources import read_bloomberg_csv
from agent.quant.ingest.splice import splice, with_returns
from agent.quant.store.snapshot import PRICE_COLUMNS, read_prices, write_snapshot


def _series(ticker, dates, rets, start, source):
    return pd.DataFrame({"ticker": ticker, "date": dates, "close": start * np.cumprod(1 + rets), "source": source})


def test_snapshot_round_trip(tmp_path):
    dates = pd.bdate_range("2024-01-01", periods=5)
    frame = with_returns(_series("SPY", dates, np.full(5, 0.01), 100, "yahoo"))
    write_snapshot(tmp_path, frame, {"extraction_date": "2024-01-08"})
    back = read_prices(tmp_path)
    assert tuple(back.columns) == PRICE_COLUMNS
    assert back["ret"].iloc[1] == pytest.approx(0.01)


def test_splice_uses_returns_so_a_level_mismatch_does_not_leave_a_jump():
    rng = np.random.default_rng(0)
    dates = pd.bdate_range("2024-01-01", periods=60)
    rets = rng.normal(0, 0.01, 60)
    # Bloomberg covers the first 40 days. Yahoo covers days 20-59 at a 10% lower level,
    # the way a dividend re-adjustment shifts Yahoo's whole history.
    history = _series("SPY", dates[:40], rets[:40], 100, "bloomberg")
    recent = _series("SPY", dates[20:], rets[20:], 90 * np.prod(1 + rets[:20]), "yahoo")
    joined, report = splice(history, recent)
    joined = joined.set_index("date")
    np.testing.assert_allclose(joined["ret"].iloc[1:].to_numpy(), rets[1:], atol=1e-12)
    assert joined["close"].iloc[-1] == pytest.approx(recent["close"].iloc[-1])
    assert set(joined.loc[joined.index <= dates[39], "source"]) == {"bloomberg"}
    assert set(joined.loc[joined.index > dates[39], "source"]) == {"yahoo"}
    assert report["SPY"]["spliced"] and not report["SPY"]["flag"]


def test_seam_check_flags_sources_that_disagree():
    dates = pd.bdate_range("2024-01-01", periods=40)
    history = _series("GLD", dates[:30], np.full(30, 0.002), 100, "bloomberg")
    recent = _series("GLD", dates[10:], np.full(30, 0.006), 100, "yahoo")
    _, report = splice(history, recent)
    assert report["GLD"]["flag"]
    assert report["GLD"]["max_abs_gap"] == pytest.approx(0.004)


def test_bloomberg_csv_headers_map_to_our_tickers(tmp_path):
    path = tmp_path / "bbg.csv"
    pd.DataFrame(
        {"Dates": ["2024-01-02", "2024-01-03"], "SPY US Equity": [470.0, 468.0], "CL1 Comdty": [70.0, 71.0]}
    ).to_csv(path, index=False)
    frame = read_bloomberg_csv(path)
    assert set(frame["ticker"]) == {"SPY", "WTI"}
    assert set(frame["source"]) == {"bloomberg"}


def test_bloomberg_xlsx_all_assets_blocks_map_to_our_tickers(tmp_path):
    from openpyxl import Workbook

    from agent.quant.ingest.sources import read_bloomberg_xlsx

    path = tmp_path / "tracker.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "All Assets"
    # Rows 1-4 are titles; row 5 (1-based) is the ticker labels used by the reader.
    ws["A5"] = "Ticker"
    ws["B5"] = "SPY US Equity"
    ws["D5"] = "Ticker"
    ws["E5"] = "CL1 Comdty"
    ws["A10"] = "Date"
    ws["B10"] = "PX_LAST"
    ws["D10"] = "Date"
    ws["E10"] = "PX_LAST"
    ws["A11"] = "#NAME?"
    ws["B11"] = 1.0
    ws["A12"] = pd.Timestamp("2024-01-02").to_pydatetime()
    ws["B12"] = 470.0
    ws["A13"] = pd.Timestamp("2024-01-03").to_pydatetime()
    ws["B13"] = 468.0
    ws["D12"] = pd.Timestamp("2024-01-02").to_pydatetime()
    ws["E12"] = 70.0
    ws["D13"] = pd.Timestamp("2024-01-03").to_pydatetime()
    ws["E13"] = 71.0
    wb.save(path)

    frame = read_bloomberg_xlsx(path)
    assert set(frame["ticker"]) == {"SPY", "WTI"}
    assert set(frame["source"]) == {"bloomberg"}
    assert len(frame) == 4
    assert float(frame.loc[frame["ticker"] == "WTI", "close"].iloc[-1]) == 71.0
