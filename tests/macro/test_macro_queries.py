"""Shared Macro query rows, independently checked against the local snapshot."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from agent.macro.handle import tools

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
    return pd.read_parquet(OBSERVATIONS)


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


@pytest.mark.parametrize("row", _rows(), ids=lambda row: row["id"])
def test_macro_row(row, frame):
    got = _pick(_call(row), row["macro"]["expect"])
    args = row["macro"]["args"]
    as_of = pd.Timestamp(row["as_of"])
    tool = row["macro"]["tool"]

    if tool == "get_macro_observation":
        series = frame.loc[
            (frame["series"] == args["series"]) & (frame["date"] <= as_of)
        ].sort_values("date")
        assert got["value"] == pytest.approx(float(series.iloc[-1]["value"]))

    elif tool == "macro_change":
        series = frame.loc[
            (frame["series"] == args["series"]) & (frame["date"] <= as_of)
        ].sort_values("date")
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
        picked = frame.loc[
            frame["series"].isin(["DGS10", "DGS2"]) & (frame["date"] <= as_of)
        ]
        wide = picked.pivot(index="date", columns="series", values="value").dropna()
        wide = wide.loc[wide.index >= as_of - pd.DateOffset(years=1)]
        assert got["value"] == pytest.approx(float((wide["DGS10"] - wide["DGS2"]).iloc[-1]))
    else:
        raise AssertionError(f"no independent check for {tool}")

    assert pd.Timestamp(got["end"]) <= as_of
    assert got["display"]
    assert got["citation_points"]

