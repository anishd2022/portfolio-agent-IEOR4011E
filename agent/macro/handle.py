"""The function the coordinator calls for Macro.

The model selects tools over a local FRED snapshot. Rows, citations, and gaps
are copied from tool returns. This function does not call FRED, Quant, or
Fundamental, and it reads no observation after request.as_of.
"""

from __future__ import annotations

from pathlib import Path

from agent.contract import Citation, Gap, Request, Result
from agent.loop import Tool, live_model, run_tool_loop
from agent.macro.catalog import SERIES
from agent.macro.store.snapshot import read_manifest
from agent.macro.tools.report_gap import report_gap
from agent.macro.tools.series import (
    COMPARISONS,
    get_macro_observation,
    macro_change,
    treasury_curve,
)

_PROMPT = Path(__file__).resolve().parent / "prompt.md"


def handle(request: Request, snapshot: Path | str | None = None, *, model=None) -> Result:
    outcome = run_tool_loop(
        _system_prompt(snapshot),
        _user(request),
        tools(request.as_of, snapshot),
        model if model is not None else live_model(),
    )
    rows: list[dict] = []
    gaps: list[Gap] = []
    for trace in outcome.traces:
        if trace.error is not None:
            continue
        if trace.name == "report_gap":
            gaps.append(Gap(trace.value["kind"], trace.value["name"]))
        else:
            rows.extend(dict(row, tool=trace.name) for row in trace.value)
    return Result(
        outcome.text,
        tuple(rows),
        (),
        tuple(_citations(rows)),
        tuple(_unique(gaps)),
    )


def _system_prompt(snapshot=None) -> str:
    """Add snapshot-specific PIT bounds so the model can explain coverage gaps."""

    prompt = _PROMPT.read_text()
    try:
        manifest = read_manifest(snapshot)
    except (FileNotFoundError, OSError, ValueError):
        return prompt
    coverage = manifest.get("point_in_time", {}).get("series_coverage", {})
    if not coverage:
        return prompt
    lines = [
        "\n\nPoint-in-time vintage coverage in this snapshot (read from its manifest):"
    ]
    for series, window in sorted(coverage.items()):
        lines.append(
            f"- {series}: {window['vintage_start']} through {window['vintage_end']}"
        )
    lines.append(
        "If a requested as_of date is outside a listed series window, report a "
        "macro_series gap and state the relevant coverage boundary. Do not use a "
        "later vintage or imply that values are known before the listed start."
    )
    return prompt + "\n".join(lines)


def tools(as_of, snapshot=None) -> list[Tool]:
    """Macro tools bound to an as_of cut and one local snapshot."""

    def observation(series: str, date: str | None = None):
        return get_macro_observation(series, date, as_of=as_of, snapshot=snapshot)

    def change(
        series: str,
        window: str = "1y",
        start: str | None = None,
        end: str | None = None,
        comparison: str = "absolute",
    ):
        return macro_change(
            series,
            window,
            start,
            end,
            comparison,
            as_of=as_of,
            snapshot=snapshot,
        )

    def curve(window: str = "1y", start: str | None = None, end: str | None = None):
        return treasury_curve(window, start, end, as_of=as_of, snapshot=snapshot)

    text = {"type": "string"}
    series = {
        "type": "string",
        "enum": list(SERIES),
        "description": "Approved FRED series ID",
    }
    window = {
        "type": "string",
        "enum": ["1m", "3m", "6m", "ytd", "1y", "3y", "5y", "10y", "max"],
    }
    return [
        Tool(
            "get_macro_observation",
            "Latest native-frequency observation on or before a date.",
            _params({"series": series, "date": text}, ("series",)),
            observation,
        ),
        Tool(
            "macro_change",
            "Absolute, percent, year-over-year, or quarterly annualized change in one macro series.",
            _params(
                {
                    "series": series,
                    "window": window,
                    "start": text,
                    "end": text,
                    "comparison": {"type": "string", "enum": list(COMPARISONS)},
                },
                ("series",),
            ),
            change,
        ),
        Tool(
            "treasury_curve",
            "Latest 10-year minus 2-year Treasury spread and its change over a period.",
            _params({"window": window, "start": text, "end": text}, ()),
            curve,
        ),
        Tool(
            "report_gap",
            "Record a price, unavailable macro series, portfolio-math, filing, or user-input hole. Do not fill it.",
            _params(
                {
                    "kind": {
                        "type": "string",
                        "enum": ["price", "macro_series", "portfolio_math", "filing", "user_input"],
                    },
                    "name": text,
                },
                ("kind", "name"),
            ),
            report_gap,
        ),
    ]


def _user(request: Request) -> str:
    names = ", ".join(request.tickers) if request.tickers else "none"
    as_of = request.as_of if request.as_of is not None else "none"
    return f"Question: {request.question}\nTickers: {names}\nas_of: {as_of}"


def _citations(rows: list[dict]) -> list[Citation]:
    citations, seen = [], set()
    for row in rows:
        if not row.get("found"):
            continue
        for point in row.get("citation_points", []):
            series = str(point["series"])
            observed = str(point["date"])
            meta = SERIES.get(series, {})
            citation = Citation(
                source="fred",
                ticker=series,
                date=observed,
                id=f"{series}@{observed}",
                form=str(meta.get("frequency", "")),
                period_end=observed,
                concept=str(row["metric"]),
            )
            key = (citation.id, citation.concept)
            if key not in seen:
                seen.add(key)
                citations.append(citation)
    return citations


def _unique(gaps: list[Gap]) -> list[Gap]:
    unique = []
    for gap in gaps:
        if gap not in unique:
            unique.append(gap)
    return unique


def _params(properties: dict, required: tuple[str, ...]) -> dict:
    return {"type": "object", "properties": properties, "required": list(required)}

