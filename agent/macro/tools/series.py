"""Point-in-time, change, and Treasury-curve tools over the local snapshot."""

from __future__ import annotations

import pandas as pd

from agent.macro.catalog import SERIES, normalize_series
from agent.macro.tools import _data as d

COMPARISONS = ("absolute", "percent", "yoy", "qoq_annualized")


def get_macro_observation(series: str, date: str | None = None, *, as_of=None, snapshot=None) -> list[dict]:
    """Latest observation on or before date, never after as_of."""

    name = normalize_series(series)
    frame = d.series_frame(name, as_of, snapshot)
    stop = d.cutoff(as_of, snapshot)
    if date:
        stop = min(pd.Timestamp(date), stop)
    picked = frame.loc[frame["date"] <= stop]
    if picked.empty:
        return [
            d.row(
                name,
                "level",
                None,
                None,
                SERIES[name]["units"],
                stop,
                stop,
                0,
                snapshot,
                calculation="raw observation; no mathematical transformation",
                citation_points=[],
                requested_date=str(stop.date()),
            )
        ]
    last = picked.iloc[-1]
    observed = last["date"]
    point = d.citation_point(last, name)
    return [
        d.row(
            name,
            "level",
            float(last["value"]),
            d.level_display(name, float(last["value"])),
            str(last["units"]),
            observed,
            observed,
            1,
            snapshot,
            calculation="raw observation; no mathematical transformation",
            citation_points=[point],
            requested_date=str(stop.date()),
            frequency=str(last["frequency"]),
            observation_date=point["observation_date"],
            release_date=point["release_date"],
            realtime_start=point["realtime_start"],
            realtime_end=point["realtime_end"],
            retrieved_at=point["retrieved_at"],
            availability_source=point["availability_source"],
        )
    ]


def macro_change(
    series: str,
    window: str = "1y",
    start: str | None = None,
    end: str | None = None,
    comparison: str = "absolute",
    *,
    as_of=None,
    snapshot=None,
) -> list[dict]:
    """Change between native-frequency observations within the requested period.

    `yoy` compares the latest release with the release on or before one year
    earlier. `qoq_annualized` compares the latest two releases and annualizes
    the ratio; it is intended for GDPC1.
    """

    name = normalize_series(series)
    comparison = str(comparison).strip().lower()
    if comparison not in COMPARISONS:
        raise ValueError(f"unknown comparison: {comparison}. Use one of {', '.join(COMPARISONS)}")
    if comparison == "qoq_annualized" and name != "GDPC1":
        raise ValueError("qoq_annualized is defined only for GDPC1 real GDP")
    frame = d.series_frame(name, as_of, snapshot)
    begin, stop = d.bounds(window, start, end, as_of, snapshot)
    available = frame.loc[frame["date"] <= stop]
    if comparison == "yoy" and not available.empty:
        last = available.iloc[-1]
        prior = available.loc[available["date"] <= last["date"] - pd.DateOffset(years=1)]
        picked = pd.concat([prior.tail(1), available.tail(1)]).drop_duplicates("date")
    elif comparison == "qoq_annualized":
        picked = available.tail(2)
    else:
        picked = available.loc[available["date"] >= begin]
    if len(picked) < 2:
        return [
            d.row(
                name,
                f"{comparison}_change",
                None,
                None,
                "percent change" if comparison != "absolute" else SERIES[name]["units"],
                begin,
                stop,
                len(picked),
                snapshot,
                calculation=f"{comparison} change requires two observations",
                citation_points=[],
            )
        ]

    first, last = picked.iloc[0], picked.iloc[-1]
    first_value, last_value = float(first["value"]), float(last["value"])
    if comparison == "absolute":
        value = last_value - first_value
        units = "percentage points" if SERIES[name]["units"] == "percent" else SERIES[name]["units"]
        calculation = "end value - start value"
    elif comparison in {"percent", "yoy"}:
        value = last_value / first_value - 1
        units = "percent change"
        calculation = "end value / start value - 1"
    else:
        value = (last_value / first_value) ** 4 - 1
        units = "percent change"
        calculation = "(current quarter / prior quarter)^4 - 1"
    points = [d.citation_point(first, name), d.citation_point(last, name)]
    return [
        d.row(
            name,
            f"{comparison}_change",
            value,
            d.change_display(value, units),
            units,
            first["date"],
            last["date"],
            len(picked),
            snapshot,
            calculation=calculation,
            citation_points=points,
            start_value=first_value,
            end_value=last_value,
            start_display=d.level_display(name, first_value),
            end_display=d.level_display(name, last_value),
            frequency=SERIES[name]["frequency"],
            start_release_date=points[0]["release_date"],
            end_release_date=points[1]["release_date"],
            availability_source=points[1]["availability_source"],
        )
    ]


def treasury_curve(
    window: str = "1y",
    start: str | None = None,
    end: str | None = None,
    *,
    as_of=None,
    snapshot=None,
) -> list[dict]:
    """Latest 10y-minus-2y spread and its change over a period."""

    begin, stop = d.bounds(window, start, end, as_of, snapshot)
    frames = []
    source_frames = {}
    for name in ("DGS10", "DGS2"):
        source = d.series_frame(name, as_of, snapshot)
        source_frames[name] = source
        frame = source.loc[:, ["date", "value"]]
        frames.append(frame.rename(columns={"value": name}).set_index("date"))
    panel = frames[0].join(frames[1], how="inner").loc[begin:stop].dropna()
    if panel.empty:
        return [
            d.row(
                "DGS10-DGS2",
                "yield_curve_spread",
                None,
                None,
                "percentage points",
                begin,
                stop,
                0,
                snapshot,
                calculation="DGS10 - DGS2",
                citation_points=[],
            )
        ]
    spread = panel["DGS10"] - panel["DGS2"]
    first_date, last_date = spread.index[0], spread.index[-1]
    latest = float(spread.iloc[-1])
    change = float(spread.iloc[-1] - spread.iloc[0])

    def points(at):
        return [
            d.citation_point(
                source_frames[name].loc[source_frames[name]["date"] == at].iloc[-1], name
            )
            for name in ("DGS10", "DGS2")
        ]

    return [
        d.row(
            "DGS10-DGS2",
            "yield_curve_spread",
            latest,
            d.change_display(latest, "percentage points"),
            "percentage points",
            last_date,
            last_date,
            1,
            snapshot,
            calculation="DGS10 - DGS2",
            citation_points=points(last_date),
            dgs10=float(panel.loc[last_date, "DGS10"]),
            dgs2=float(panel.loc[last_date, "DGS2"]),
        ),
        d.row(
            "DGS10-DGS2",
            "yield_curve_change",
            change,
            d.change_display(change, "percentage points"),
            "percentage points",
            first_date,
            last_date,
            len(spread),
            snapshot,
            calculation="ending (DGS10 - DGS2) - starting (DGS10 - DGS2)",
            citation_points=points(first_date) + points(last_date),
            start_spread=float(spread.iloc[0]),
            end_spread=float(spread.iloc[-1]),
        ),
    ]

