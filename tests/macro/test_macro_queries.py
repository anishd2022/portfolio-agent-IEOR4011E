"""Shared Macro query rows, independently checked against the local snapshot."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from agent.macro.handle import tools
from agent.macro.store.snapshot import read_observations

ROOT = Path(__file__).resolve().parents[2]
QUERIES = ROOT / "tests" / "queries.yaml"
OBSERVATIONS = ROOT / "data" / "macro" / "observations.parquet"

pytestmark = pytest.mark.skipif(
    not OBSERVATIONS.is_file(),
    reason="no Macro snapshot; run python -m agent.macro.ingest",
)


def _rows():
    return [row for row in yaml.safe_load(QUERIES.read_text()) if row.get("macro_run")]


@pytest.fixture(scope="module")
def frame():
    return read_observations(OBSERVATIONS.parent)


def _call(row):
    bound = {tool.name: tool.function for tool in tools(row["as_of"])}
    return bound[row["macro"]["tool"]](**row["macro"]["args"])


def _pick(rows, expect):
    hits = [
        item
        for item in rows
        if all(item.get(key) == value for key, value in expect.items())
    ]
    assert hits, expect
    return hits[0]


def _point_in_time(frame, series, as_of):
    picked = frame.loc[
        (frame["series"] == series)
        & (frame["date"] <= as_of)
        & (frame["realtime_start"] <= as_of)
        & (frame["realtime_end"] >= as_of)
    ]
    return picked.sort_values(["date", "realtime_start"]).drop_duplicates("date", keep="last")


@pytest.mark.parametrize("row", _rows(), ids=lambda row: row["id"])
def test_macro_row(row, frame):
    got = _pick(_call(row), row["macro"]["expect"])
    args = row["macro"]["args"]
    as_of = pd.Timestamp(row["as_of"])
    tool = row["macro"]["tool"]

    if tool == "get_macro_observation":
        series = _point_in_time(frame, args["series"], as_of)
        assert got["value"] == pytest.approx(float(series.iloc[-1]["value"]))

    elif tool == "macro_change":
        series = _point_in_time(frame, args["series"], as_of)
        comparison = args["comparison"]
        if comparison == "yoy":
            last = series.iloc[-1]
            prior = series.loc[series["date"] <= last["date"] - pd.DateOffset(years=1)].iloc[-1]
            want = float(last["value"] / prior["value"] - 1)
        elif comparison == "qoq_annualized":
            want = float((series.iloc[-1]["value"] / series.iloc[-2]["value"]) ** 4 - 1)
        else:
            begin = as_of - pd.DateOffset(years=1)
            picked = series.loc[series["date"] >= begin]
            want = float(picked.iloc[-1]["value"] - picked.iloc[0]["value"])
        assert got["value"] == pytest.approx(want)

    elif tool == "treasury_curve":
        picked = pd.concat(
            [_point_in_time(frame, name, as_of) for name in ("DGS10", "DGS2")],
            ignore_index=True,
        )
        wide = picked.pivot(index="date", columns="series", values="value").dropna()
        wide = wide.loc[wide.index >= as_of - pd.DateOffset(years=1)]
        assert got["value"] == pytest.approx(float((wide["DGS10"] - wide["DGS2"]).iloc[-1]))
    else:
        raise AssertionError(f"no independent check for {tool}")

    assert pd.Timestamp(got["end"]) <= as_of
    assert got["display"]
    assert got["citation_points"]

