"""The snapshot round-trips, Bloomberg history splices onto Yahoo on returns, and the seam check works."""

import json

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


# ---------- Bloomberg screening, drift check, and merge (13 Nov fixes)


def test_drift_check_flags_a_source_without_dividends():
    # Same daily moves except a 1.5% ex-dividend drop each quarter that the price-only
    # source shows and the adjusted source does not. The last 20 days have no ex-date,
    # so only the full-overlap drift catches it.
    dates = pd.bdate_range("2023-01-02", periods=400)
    base = np.random.default_rng(1).normal(0.0003, 0.008, 400)
    price_only = base.copy()
    price_only[[60, 120, 180, 240, 300]] -= 0.015
    history = _series("SPY", dates[:390], price_only[:390], 100, "bloomberg")
    recent = _series("SPY", dates, base, 100, "yahoo")
    _, report = splice(history, recent)
    assert report["SPY"]["max_abs_gap"] < 1e-12
    assert report["SPY"]["annual_drift"] < -0.005
    assert report["SPY"]["flag"]


def test_screen_keeps_only_bloomberg_series_that_may_supply_history():
    from agent.quant.ingest.__main__ import _screen_bloomberg

    dates = pd.bdate_range("2024-01-01", periods=3)
    names = ["SPY", "AAPL", "XLK", "WTI", "EURUSD", "USGG10YR", "LBUSTRUU"]
    history = pd.concat([_series(n, dates, np.zeros(3), 100, "bloomberg") for n in names])
    kept, skipped = _screen_bloomberg(history)
    assert set(kept["ticker"]) == {"WTI", "EURUSD"}
    assert skipped == {
        "macro_rates": ["USGG10YR"],
        "price_only_bloomberg": ["AAPL", "SPY", "XLK"],
        "no_yahoo_feed": ["LBUSTRUU"],
    }


def _all_assets(path, blocks):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "All Assets"
    for i, (bbg, frame) in enumerate(blocks):
        col = 1 + 3 * i
        ws.cell(5, col, "Ticker")
        ws.cell(5, col + 1, bbg)
        for j, (day, price) in enumerate(frame.itertuples(index=False)):
            ws.cell(11 + j, col, day.to_pydatetime())
            ws.cell(11 + j, col + 1, float(price))
    wb.save(path)


def test_tracker_ingest_never_replaces_adjusted_stock_prices(tmp_path, monkeypatch):
    import agent.quant.ingest.__main__ as ingest

    dates = pd.bdate_range("2024-01-01", periods=60)
    rng = np.random.default_rng(3)
    spy_adjusted = _series("SPY", dates, rng.normal(0.0004, 0.01, 60), 470, "yahoo")
    write_snapshot(tmp_path, with_returns(spy_adjusted), {"extraction_date": "2024-03-25"})

    spy_px_last = spy_adjusted.assign(close=spy_adjusted["close"] * 0.97)  # a different, price-only level
    wti = _series("WTI", dates[:50], rng.normal(0, 0.02, 50), 70, "bloomberg")
    rate = _series("USGG10YR", dates, np.zeros(60), 4.2, "bloomberg")
    _all_assets(tmp_path / "all_assets.xlsx", [
        ("SPY US Equity", spy_px_last[["date", "close"]]),
        ("CL1 Comdty", wti[["date", "close"]]),
        ("USGG10YR Index", rate[["date", "close"]]),
    ])

    def fake_yahoo(tickers, start, end=None, **_):
        out = []
        if "WTI" in tickers:
            tail = wti.iloc[-1]["close"] * np.cumprod(1 + rng.normal(0, 0.02, 30))
            out.append(pd.DataFrame({"ticker": "WTI", "date": dates[30:], "close": np.r_[wti["close"].iloc[30:].to_numpy(), tail[:10]], "source": "yahoo"}))
        if "SPY" in tickers:
            out.append(spy_adjusted.assign(source="yahoo"))
        return pd.concat(out, ignore_index=True)

    monkeypatch.setattr(ingest, "fetch_yahoo", fake_yahoo)
    ingest.main(["--bloomberg-xlsx", str(tmp_path / "all_assets.xlsx"), "--snapshot", str(tmp_path)])

    prices = read_prices(tmp_path)
    spy = prices.loc[prices["ticker"] == "SPY"]
    assert set(spy["source"]) == {"yahoo"}
    np.testing.assert_allclose(spy["close"].to_numpy(), spy_adjusted["close"].to_numpy())
    assert "WTI" in set(prices["ticker"]) and "USGG10YR" not in set(prices["ticker"])
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["skipped"]["price_only_bloomberg"] == ["SPY"]
    assert manifest["skipped"]["macro_rates"] == ["USGG10YR"]


def test_a_ticker_refresh_merges_instead_of_wiping_the_snapshot(tmp_path, monkeypatch):
    import agent.quant.ingest.__main__ as ingest

    dates = pd.bdate_range("2024-01-01", periods=10)
    both = pd.concat([_series("SPY", dates, np.full(10, 0.001), 100, "yahoo"),
                      _series("TLT", dates, np.full(10, -0.001), 100, "yahoo")])
    write_snapshot(tmp_path, with_returns(both), {"extraction_date": "2024-01-15"})
    monkeypatch.setattr(ingest, "fetch_yahoo",
                        lambda tickers, start, end=None, **_: _series("SPY", dates, np.full(10, 0.002), 100, "yahoo"))
    ingest.main(["--ticker", "SPY", "--snapshot", str(tmp_path)])
    prices = read_prices(tmp_path)
    assert set(prices["ticker"]) == {"SPY", "TLT"}
    assert prices.loc[prices["ticker"] == "SPY", "ret"].dropna().iloc[0] == pytest.approx(0.002)
