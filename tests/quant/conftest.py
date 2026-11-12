"""A small synthetic price snapshot. Seeded, so every number is reproducible.

AAA, BBB, SPY trade on weekdays. BTC-USD trades every day, which is what broke
Monday returns in the first prototype.
"""

import numpy as np
import pandas as pd
import pytest

from agent.quant.ingest.splice import with_returns
from agent.quant.store.snapshot import write_snapshot

AS_OF = "2024-12-31"


def build_prices() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    weekdays = pd.bdate_range("2019-01-01", "2025-06-30")
    alldays = pd.date_range("2019-01-01", "2025-06-30")
    market = rng.normal(0.0004, 0.01, len(weekdays))
    series = {
        "SPY": market,
        "AAA": 1.3 * market + rng.normal(0.0002, 0.008, len(weekdays)),
        "BBB": -0.4 * market + rng.normal(0.0001, 0.005, len(weekdays)),
    }
    frames = []
    for ticker, rets in series.items():
        close = 100 * np.cumprod(1 + rets)
        frames.append(pd.DataFrame({"ticker": ticker, "date": weekdays, "close": close, "source": "fixture"}))
    btc = 20000 * np.cumprod(1 + rng.normal(0.001, 0.03, len(alldays)))
    frames.append(pd.DataFrame({"ticker": "BTC-USD", "date": alldays, "close": btc, "source": "fixture"}))
    return with_returns(pd.concat(frames, ignore_index=True))


@pytest.fixture(scope="session")
def snapshot(tmp_path_factory):
    path = tmp_path_factory.mktemp("quant")
    write_snapshot(path, build_prices(), {"extraction_date": "2025-07-01"})
    return path


@pytest.fixture(scope="session")
def wide(snapshot):
    frame = pd.read_parquet(snapshot / "prices.parquet")
    return frame.pivot(index="date", columns="ticker", values="close")
