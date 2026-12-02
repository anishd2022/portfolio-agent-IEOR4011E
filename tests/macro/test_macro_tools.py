"""Macro tools are checked with independent pandas arithmetic."""

import pandas as pd
import pytest

from agent.macro.catalog import SERIES
from agent.macro.catalog import normalize_series
from agent.macro.store.snapshot import read_observations, write_snapshot
from agent.macro.tools.series import get_macro_observation, macro_change, treasury_curve


def _series(snapshot, name):
    frame = read_observations(snapshot)
    return frame.loc[frame["series"] == name].set_index("date")["value"]


@pytest.mark.parametrize("series", ["SOFR", "DGS5", "DFII10", "T10YIE"])
def test_new_rate_series_are_retrievable_with_point_in_time_citations(macro_snapshot, series):
    row = get_macro_observation(series.lower(), as_of="2024-12-31", snapshot=macro_snapshot)[0]
    raw = _series(macro_snapshot, series).loc[:"2024-12-31"]
    assert row["value"] == pytest.approx(raw.iloc[-1])
    assert row["series"] == series
    assert row["units"] == "percent"
    assert row["release_date"] <= "2024-12-31"
    assert row["citation_points"][0]["series"] == series
    assert normalize_series(series) == series


def test_observation_uses_the_last_release_not_after_as_of(macro_snapshot):
    row = get_macro_observation(
        "DGS10", "2025-01-15", as_of="2024-06-15", snapshot=macro_snapshot
    )[0]
    series = _series(macro_snapshot, "DGS10").loc[:"2024-06-15"]
    assert row["value"] == pytest.approx(series.iloc[-1])
    assert row["end"] == str(series.index[-1].date())
    assert pd.Timestamp(row["end"]) <= pd.Timestamp("2024-06-15")
    assert row["display"].endswith("%")


def test_cutoff_after_snapshot_extraction_uses_the_last_supported_vintage(macro_snapshot):
    row = get_macro_observation("DGS10", as_of="2025-02-01", snapshot=macro_snapshot)[0]
    assert row["end"] <= "2025-01-02"
    assert row["release_date"] <= "2025-01-02"


def test_observation_uses_only_the_vintage_available_as_of(tmp_path):
    meta = SERIES["DGS10"]
    frame = pd.DataFrame(
        {
            "series": ["DGS10", "DGS10", "DGS10"],
            "date": ["2024-01-01", "2024-01-01", "2024-02-01"],
            "observation_date": ["2024-01-01", "2024-01-01", "2024-02-01"],
            "release_date": ["2024-01-02", "2024-02-15", "2024-03-01"],
            "retrieved_at": ["2024-04-01T12:00:00Z"] * 3,
            "realtime_start": ["2024-01-02", "2024-02-15", "2024-03-01"],
            "realtime_end": ["2024-02-14", "2024-04-01", "2024-04-01"],
            "availability_source": ["FRED/ALFRED vintage interval"] * 3,
            "value": [4.0, 4.2, 4.5],
            "source": ["FRED API"] * 3,
            "name": [meta["name"]] * 3,
            "frequency": [meta["frequency"]] * 3,
            "units": [meta["units"]] * 3,
        }
    )
    write_snapshot(
        tmp_path, frame,
        {"extraction_date": "2024-04-01", "retrieved_at": "2024-04-01T12:00:00Z"},
    )

    initial = get_macro_observation("DGS10", as_of="2024-02-10", snapshot=tmp_path)[0]
    revised = get_macro_observation("DGS10", as_of="2024-02-20", snapshot=tmp_path)[0]
    next_release = get_macro_observation("DGS10", as_of="2024-03-02", snapshot=tmp_path)[0]

    assert initial["value"] == pytest.approx(4.0)
    assert initial["release_date"] == "2024-01-02"
    assert revised["value"] == pytest.approx(4.2)
    assert revised["release_date"] == "2024-02-15"
    assert next_release["value"] == pytest.approx(4.5)
    assert next_release["observation_date"] == "2024-02-01"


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

