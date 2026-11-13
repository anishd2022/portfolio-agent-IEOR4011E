"""Universe A is in the shared universe file, and the price snapshot covers those rows.

The frozen S&P 500 names share the universe file and are not priced yet.
"""

from pathlib import Path

import pandas as pd
import pytest

from agent.quant.instruments import UNIVERSE_A
from agent.universe import load_universe

PRICES = Path(__file__).resolve().parents[2] / "data" / "quant" / "prices.parquet"


def test_universe_a_is_in_the_shared_file_with_quant_tags():
    universe = load_universe().set_index("ticker")
    for instrument in UNIVERSE_A:
        row = universe.loc[instrument.ticker]
        assert row["asset_class"] == instrument.asset_class
        assert row["filing_tag"] == "fund"
    assert "BTC-USD" not in universe.index
    assert "ETH-USD" not in universe.index


def test_universe_a_spans_every_sleeve():
    classes = {i.asset_class for i in UNIVERSE_A}
    assert classes == {"equity", "bond", "commodity", "fx"}
    assert "crypto" not in classes
    assert 30 <= len(UNIVERSE_A) <= 50
    assert sum(i.tier == "core" for i in UNIVERSE_A) == 29


@pytest.mark.skipif(not PRICES.is_file(), reason="no Quant snapshot")
def test_snapshot_prices_universe_a():
    priced = set(pd.read_parquet(PRICES, columns=["ticker"])["ticker"])
    assert {instrument.ticker for instrument in UNIVERSE_A} <= priced


def test_every_universe_v2_instrument_has_a_live_yahoo_feed():
    from agent.quant.universe_v2 import UNIVERSE_V2

    assert all(asset.yahoo for asset in UNIVERSE_V2)
    assert all(asset.owner == "quant" for asset in UNIVERSE_V2)  # rates are Macro's, listed only to be skipped


def test_universe_v2_is_in_the_shared_file():
    from agent.quant.universe_v2 import FUTURES, UNIVERSE_V2

    universe = load_universe().set_index("ticker")
    for asset in UNIVERSE_V2:
        assert asset.ticker in universe.index, asset.ticker
        if asset.group not in {"stocks", "etfs"}:
            assert universe.loc[asset.ticker, "filing_tag"] == "no-filing"
    assert all("(front-month future)" in universe.loc[t, "name"] for t in FUTURES)


@pytest.mark.skipif(not PRICES.is_file(), reason="no Quant snapshot")
def test_snapshot_prices_universe_v2_from_yahoo_only():
    from agent.quant.universe_v2 import QUANT_TICKERS

    prices = pd.read_parquet(PRICES, columns=["ticker", "source"])
    assert set(QUANT_TICKERS) <= set(prices["ticker"])
    # The committed snapshot holds no Bloomberg data: the terminal licence bars redistribution.
    assert set(prices["source"]) == {"yahoo"}
