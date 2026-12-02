"""A small synthetic price snapshot. Seeded, so every number is reproducible.

AAA, BBB, SPY trade on weekdays. ALLDAY trades every calendar day, which is what
broke Monday returns in the first prototype when a 7-day series sat in the panel.
"""

import numpy as np
import pandas as pd
import pytest

from agent.quant.ingest.splice import with_returns
from agent.quant.store.snapshot import write_snapshot
from agent.macro.store.snapshot import write_snapshot as write_macro_snapshot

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
    allday = 100 * np.cumprod(1 + rng.normal(0.001, 0.03, len(alldays)))
    frames.append(pd.DataFrame({"ticker": "ALLDAY", "date": alldays, "close": allday, "source": "fixture"}))

    # WTI: a front-month future with a negative close on 2020-04-20, like the real one.
    wti = 60 * np.cumprod(1 + rng.normal(0, 0.02, len(weekdays)))
    wti[weekdays.get_loc(pd.Timestamp("2020-04-20"))] = -37.63
    frames.append(pd.DataFrame({"ticker": "WTI", "date": weekdays, "close": wti, "source": "fixture"}))
    # Gold: a mixed-case Universe v2 ticker.
    gold = 1500 * np.cumprod(1 + rng.normal(0.0003, 0.009, len(weekdays)))
    frames.append(pd.DataFrame({"ticker": "Gold", "date": weekdays, "close": gold, "source": "fixture"}))
    # STALE stops in mid-2024, like a Bloomberg-only series after its last export.
    stale_days = weekdays[weekdays <= "2024-06-28"]
    stale = 100 * np.cumprod(1 + rng.normal(0, 0.01, len(stale_days)))
    frames.append(pd.DataFrame({"ticker": "STALE", "date": stale_days, "close": stale, "source": "fixture"}))
    # HOLEY misses two months in 2021, like Yahoo's platinum and palladium history.
    holey_days = weekdays[(weekdays < "2021-03-01") | (weekdays > "2021-04-30")]
    holey = 100 * np.cumprod(1 + rng.normal(0, 0.01, len(holey_days)))
    frames.append(pd.DataFrame({"ticker": "HOLEY", "date": holey_days, "close": holey, "source": "fixture"}))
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


@pytest.fixture(scope="session")
def rate_macro_snapshot(tmp_path_factory):
    dates = pd.bdate_range("2018-01-01", "2024-12-31")
    step = np.arange(len(dates), dtype=float)
    values = 3.2 + 0.35 * np.sin(step / 31) + 0.2 * np.sin(step / 7) + step / 3000
    frame = pd.DataFrame({
        "series": "DGS10", "date": dates, "value": values,
        "source": "FRED", "name": "10-Year Treasury Constant Maturity Rate",
        "frequency": "Daily", "units": "percent",
    })
    path = tmp_path_factory.mktemp("rate-macro")
    write_macro_snapshot(path, frame, {"extraction_date": "2025-01-02", "source": "fixture"})
    return path
