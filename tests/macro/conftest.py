"""Small native-frequency Macro snapshot used by offline tests."""

import pandas as pd
import pytest

from agent.macro.catalog import SERIES
from agent.macro.store.snapshot import write_snapshot


def _frame(series, dates, values):
    meta = SERIES[series]
    return pd.DataFrame(
        {
            "series": series,
            "date": dates,
            "value": values,
            "source": "FRED",
            "name": meta["name"],
            "frequency": meta["frequency"],
            "units": meta["units"],
        }
    )


def build_observations():
    daily = pd.bdate_range("2023-01-02", "2024-12-31")
    step = pd.Series(range(len(daily)), dtype="float64")
    monthly = pd.date_range("2023-01-01", "2024-12-01", freq="MS")
    quarterly = pd.date_range("2023-01-01", "2024-10-01", freq="QS")
    return pd.concat(
        [
            _frame("DFF", daily, 4.0 + step / 1000),
            _frame("DGS2", daily, 3.0 + step / 1000),
            _frame("DGS10", daily, 3.5 + step / 800),
            _frame("CPIAUCSL", monthly, [300 + i for i in range(len(monthly))]),
            _frame("GDPC1", quarterly, [22000, 22200, 22400, 22600, 22900, 23100, 23300, 23600]),
            _frame("UNRATE", monthly, [3.5 + (i % 5) / 10 for i in range(len(monthly))]),
        ],
        ignore_index=True,
    )


@pytest.fixture(scope="session")
def macro_snapshot(tmp_path_factory):
    path = tmp_path_factory.mktemp("macro")
    write_snapshot(
        path,
        build_observations(),
        {"extraction_date": "2025-01-02", "source": "fixture"},
    )
    return path

