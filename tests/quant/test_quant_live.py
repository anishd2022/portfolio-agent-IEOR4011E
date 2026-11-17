"""Live fetching (off by default) and the --update job. No network: Yahoo is faked."""

import json

import numpy as np
import pandas as pd
import pytest

from agent.quant.ingest.__main__ import _yahoo_symbol
from agent.quant.ingest.update import update_snapshot
from agent.quant.store.snapshot import read_prices, write_snapshot
from agent.quant.tools import _data, live
from agent.quant.tools.market import get_price, return_stats
from agent.quant.tools.portfolio import portfolio_risk

from conftest import build_prices


def fake_fetch(calls):
    def fetch(tickers, start, end):
        calls.append((tuple(tickers), start, end))
        days = pd.bdate_range(start, pd.Timestamp(end) - pd.Timedelta(days=1))
        frames = []
        for ticker in tickers:
            seed = sum(map(ord, ticker))
            close = 100 * np.cumprod(1 + np.random.default_rng(seed).normal(0.0003, 0.01, len(days)))
            frames.append(pd.DataFrame({"ticker": ticker, "date": days, "close": close, "source": "yahoo"}))
        return pd.concat(frames, ignore_index=True)
    return fetch


@pytest.fixture
def snap(tmp_path):
    # SPY and the fixture names end on 2025-06-30.
    write_snapshot(tmp_path, build_prices(), {"extraction_date": "2025-07-01"})
    return tmp_path


@pytest.fixture
def live_on(monkeypatch):
    calls = []
    monkeypatch.setenv(live.ENV, "1")
    monkeypatch.setattr(live, "_env_loaded", True)
    monkeypatch.setattr(live, "FETCH", fake_fetch(calls))
    live._tried.clear()
    _data._cached.cache_clear()
    yield calls
    live._tried.clear()
    _data._cached.cache_clear()


def test_live_fetching_is_off_by_default(monkeypatch, snap):
    monkeypatch.delenv(live.ENV, raising=False)
    monkeypatch.setattr(live, "_env_loaded", True)
    calls = []
    monkeypatch.setattr(live, "FETCH", fake_fetch(calls))
    _data._cached.cache_clear()
    rows = return_stats(["SPY"], "1y", as_of="2025-08-29", benchmark="", snapshot=snap)
    assert calls == []
    assert rows[0]["end"] == "2025-06-30"  # stops at the snapshot
    assert not any(r.get("live_fetch") for r in rows)


def test_recent_days_are_fetched_and_every_row_says_so(live_on, snap):
    rows = return_stats(["SPY"], "1y", as_of="2025-08-29", benchmark="", snapshot=snap)
    assert rows[0]["end"] == "2025-08-29"
    assert all(r["live_fetch"] for r in rows)
    assert any("fetched live from Yahoo" in w for w in rows[0]["warnings"])
    assert live_on and live_on[0][0] == ("SPY",)
    files = list((snap / "live").glob("*.parquet"))
    assert len(files) == 1
    assert read_prices(snap)["date"].max() == pd.Timestamp("2025-06-30")  # the committed file is untouched


def test_a_stored_window_needs_no_fetch_and_carries_no_live_flag(live_on, snap):
    rows = portfolio_risk({"AAA": 0.6, "BBB": 0.4}, "1y", as_of="2024-12-31", snapshot=snap)
    assert live_on == []
    assert not any(r.get("live_fetch") for r in rows)


def test_a_universe_stock_that_is_not_stored_is_fetched_whole(live_on, snap):
    assert _yahoo_symbol("NVDA") == "NVDA"  # an S&P 500 filer in data/universe.parquet
    row = get_price("NVDA", as_of="2025-06-27", snapshot=snap)[0]
    assert row["found"] and row["live_fetch"]
    assert live_on[0][0] == ("NVDA",)


def test_an_unknown_ticker_is_never_fetched(live_on, snap):
    with pytest.raises(ValueError, match="no prices"):
        get_price("NOTATICKER", as_of="2025-06-27", snapshot=snap)
    assert live_on == []


def test_earlier_history_is_fetched_once(live_on, snap):
    rows = return_stats(["SPY"], "10y", as_of="2024-12-31", benchmark="", snapshot=snap)
    assert rows[0]["start"] < "2019-01-01"  # the fixture starts in 2019
    calls = len(live_on)
    return_stats(["SPY"], "10y", as_of="2024-12-31", benchmark="", snapshot=snap)
    assert len(live_on) == calls  # not asked again


def test_live_and_committed_rows_join_on_returns(live_on, snap):
    before = read_prices(snap)
    spy = before.loc[before["ticker"] == "SPY"].set_index("date")["ret"]
    return_stats(["SPY"], "1y", as_of="2025-08-29", benchmark="", snapshot=snap)
    after = _data.prices(snap)
    joined = after.loc[after["ticker"] == "SPY"].set_index("date")["ret"]
    # Committed days keep their own returns; the live days follow on without a jump.
    np.testing.assert_allclose(joined.loc[spy.index].dropna(), spy.dropna(), atol=1e-12)
    assert joined.loc["2025-07-01":].abs().max() < 0.06


# ---------- the update job


def test_update_fills_recent_days_and_history_then_skips_history_next_time(snap):
    calls = []
    fetch = fake_fetch(calls)
    report = update_snapshot(snap, tickers=["SPY", "AAA"], start="2015-01-01", end="2025-09-01",
                             fetch=fetch, yahoo_symbol=lambda name: name)
    prices = read_prices(snap)
    spy = prices.loc[prices["ticker"] == "SPY", "date"]
    assert spy.max() == pd.Timestamp("2025-08-29") and spy.min() < pd.Timestamp("2016-01-01")
    assert set(report["recent"]) == {"SPY", "AAA"} and set(report["history"]) == {"SPY", "AAA"}
    manifest = json.loads((snap / "manifest.json").read_text())
    assert manifest["history_checked"]["SPY"] == "2015-01-01"

    calls.clear()
    update_snapshot(snap, tickers=["SPY"], start="2015-01-01", end="2025-09-01",
                    fetch=fetch, yahoo_symbol=lambda name: name)
    assert all(start != "2015-01-01" for _, start, _ in calls)  # history not asked again


def test_update_folds_live_files_into_the_snapshot(live_on, snap):
    return_stats(["SPY"], "1y", as_of="2025-08-29", benchmark="", snapshot=snap)
    assert list((snap / "live").glob("*.parquet"))
    report = update_snapshot(snap, tickers=["SPY"], start="2019-01-01", end="2025-09-01",
                             fetch=fake_fetch([]), yahoo_symbol=lambda name: name)
    assert report["absorbed_live_files"] == 1
    assert not list((snap / "live").glob("*.parquet"))
    stored = read_prices(snap)
    assert set(stored["source"]) <= {"fixture", "yahoo"}  # nothing labelled live in the committed file
    assert stored.loc[stored["ticker"] == "SPY", "date"].max() == pd.Timestamp("2025-08-29")


def test_a_later_question_can_go_further_back_than_an_earlier_one(live_on, snap):
    return_stats(["SPY"], "1y", as_of="2017-12-31", benchmark="", snapshot=snap)
    first = _data.prices(snap).query("ticker == 'SPY'")["date"].min()
    return_stats(["SPY"], "1y", as_of="2012-12-31", benchmark="", snapshot=snap)
    assert _data.prices(snap).query("ticker == 'SPY'")["date"].min() < first
    earliest = snap / "live" / "earliest.json"
    assert not earliest.exists() or "SPY" not in json.loads(earliest.read_text())


def test_a_fund_that_launched_later_is_remembered(live_on, snap, monkeypatch):
    calls = []
    inner = fake_fetch(calls)

    def launched_2018(tickers, start, end):  # Yahoo has nothing before 2018-06-01
        frame = inner(tickers, start, end)
        return frame.loc[frame["date"] >= "2018-06-01"]

    monkeypatch.setattr(live, "FETCH", launched_2018)
    return_stats(["SPY"], "10y", as_of="2024-12-31", benchmark="", snapshot=snap)
    assert json.loads((snap / "live" / "earliest.json").read_text())["SPY"] == "2018-06-01"


# ---------- 16 Nov regression: a fake return across two downloads


def _rets(frame, ticker):
    return frame.loc[frame["ticker"] == ticker].set_index("date")["ret"]


def consistent_fetch(stored):
    """A fake Yahoo that agrees with the stored days, as the real one does, at a rescaled
    level (as after a dividend), and makes up the days the snapshot does not have."""
    invent = fake_fetch([])

    def fetch(tickers, start, end):
        out = []
        for ticker in tickers:
            made = invent([ticker], start, end).set_index("date")
            have = stored.loc[stored["ticker"] == ticker].set_index("date")["close"]
            common = made.index.intersection(have.index)
            if len(common):
                made.loc[common, "close"] = have.loc[common] * 0.97
            out.append(made.reset_index())
        return pd.concat(out, ignore_index=True)
    return fetch


def test_update_with_history_and_recent_parts_keeps_every_stored_return(snap):
    before = read_prices(snap)
    update_snapshot(snap, tickers=["SPY", "AAA"], start="2015-01-01", end="2025-09-01",
                    fetch=consistent_fetch(before), yahoo_symbol=lambda name: name)
    after = read_prices(snap)
    for ticker in ("SPY", "AAA"):
        old, new = _rets(before, ticker).dropna(), _rets(after, ticker)
        # The first recent day (late June 2025) used to get a return measured from 2019.
        np.testing.assert_allclose(new.loc[old.index[1:]], old.iloc[1:], atol=1e-12)
        assert new.abs().max() < 0.2


def test_live_files_years_apart_do_not_invent_a_return(live_on, snap):
    before = _rets(read_prices(snap), "SPY").dropna()
    return_stats(["SPY"], "10y", as_of="2024-12-31", benchmark="", snapshot=snap)  # history file
    return_stats(["SPY"], "1y", as_of="2025-08-29", benchmark="", snapshot=snap)  # recent file
    joined = _rets(_data.prices(snap), "SPY")
    np.testing.assert_allclose(joined.loc[before.index[1:]], before.iloc[1:], atol=1e-12)
    assert joined.abs().max() < 0.2
    update_snapshot(snap, tickers=["SPY"], start="2015-01-01", end="2025-09-01",
                    fetch=fake_fetch([]), yahoo_symbol=lambda name: name)
    assert _rets(read_prices(snap), "SPY").abs().max() < 0.2
