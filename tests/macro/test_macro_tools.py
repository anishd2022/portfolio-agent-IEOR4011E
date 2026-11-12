"""Macro tools are checked with independent pandas arithmetic."""

import pandas as pd
import pytest

from agent.macro.store.snapshot import read_observations
from agent.macro.tools.series import get_macro_observation, macro_change, treasury_curve


def _series(snapshot, name):
    frame = read_observations(snapshot)
    return frame.loc[frame["series"] == name].set_index("date")["value"]


def test_observation_uses_the_last_release_not_after_as_of(macro_snapshot):
    row = get_macro_observation(
        "DGS10", "2025-01-15", as_of="2024-06-15", snapshot=macro_snapshot
    )[0]
    series = _series(macro_snapshot, "DGS10").loc[:"2024-06-15"]
    assert row["value"] == pytest.approx(series.iloc[-1])
    assert row["end"] == str(series.index[-1].date())
    assert pd.Timestamp(row["end"]) <= pd.Timestamp("2024-06-15")
    assert row["display"].endswith("%")


def test_cpi_yoy_is_recomputed_independently(macro_snapshot):
    row = macro_change(
        "CPIAUCSL", comparison="yoy", as_of="2024-12-31", snapshot=macro_snapshot
    )[0]
    series = _series(macro_snapshot, "CPIAUCSL")
    want = series.loc["2024-12-01"] / series.loc["2023-12-01"] - 1
    assert row["value"] == pytest.approx(want)
    assert row["start"] == "2023-12-01"
    assert row["end"] == "2024-12-01"
    assert row["calculation"] == "end value / start value - 1"


def test_real_gdp_qoq_annualized_is_recomputed_independently(macro_snapshot):
    row = macro_change(
        "GDPC1",
        comparison="qoq_annualized",
        as_of="2024-12-31",
        snapshot=macro_snapshot,
    )[0]
    series = _series(macro_snapshot, "GDPC1")
    want = (series.iloc[-1] / series.iloc[-2]) ** 4 - 1
    assert row["value"] == pytest.approx(want)
    assert row["units"] == "percent change"


def test_qoq_annualized_is_not_applied_to_a_rate(macro_snapshot):
    with pytest.raises(ValueError, match="only for GDPC1"):
        macro_change(
            "DFF",
            comparison="qoq_annualized",
            as_of="2024-12-31",
            snapshot=macro_snapshot,
        )


def test_unemployment_absolute_change_is_percentage_points(macro_snapshot):
    row = macro_change(
        "UNRATE",
        start="2024-01-01",
        end="2024-12-31",
        comparison="absolute",
        as_of="2024-12-31",
        snapshot=macro_snapshot,
    )[0]
    series = _series(macro_snapshot, "UNRATE").loc["2024-01-01":"2024-12-31"]
    assert row["value"] == pytest.approx(series.iloc[-1] - series.iloc[0])
    assert row["units"] == "percentage points"


def test_curve_is_dgs10_minus_dgs2_and_cites_both(macro_snapshot):
    rows = treasury_curve(
        start="2024-01-01",
        end="2024-12-31",
        as_of="2024-12-31",
        snapshot=macro_snapshot,
    )
    latest, change = rows
    ten = _series(macro_snapshot, "DGS10").loc["2024-01-01":"2024-12-31"]
    two = _series(macro_snapshot, "DGS2").loc["2024-01-01":"2024-12-31"]
    spread = ten - two
    assert latest["value"] == pytest.approx(spread.iloc[-1])
    assert change["value"] == pytest.approx(spread.iloc[-1] - spread.iloc[0])
    assert {point["series"] for point in latest["citation_points"]} == {"DGS10", "DGS2"}

