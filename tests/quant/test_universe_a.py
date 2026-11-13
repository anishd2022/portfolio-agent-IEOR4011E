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
