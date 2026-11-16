"""End-to-end Macro Agent demo with no API key or network.

Run from the repository root:

    python demos/macro_demo.py

By default this writes a temporary, clearly labelled synthetic fixture. Once
the public FRED snapshot exists, run the same flow against real data:

    python demos/macro_demo.py --snapshot data/macro
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.contract import Request
from agent.loop import ModelTurn, ScriptedModel, ToolCall
from agent.macro.catalog import SERIES
from agent.macro.handle import handle
from agent.macro.store.snapshot import write_snapshot
from agent.macro.tools.series import get_macro_observation, macro_change, treasury_curve

AS_OF = "2024-12-31"


def build_demo_snapshot(path: Path) -> None:
    """Write deterministic synthetic data used only for the software demo."""

    daily = pd.bdate_range("2023-01-02", AS_OF)
    monthly = pd.date_range("2023-01-01", "2024-12-01", freq="MS")
    quarterly = pd.date_range("2023-01-01", "2024-10-01", freq="QS")
    step = pd.Series(range(len(daily)), dtype="float64")
    frames = [
        _frame("DFF", daily, 4.00 + step / 1000),
        _frame("DGS2", daily, 3.00 + step / 1000),
        _frame("DGS10", daily, 3.50 + step / 800),
        _frame("CPIAUCSL", monthly, [300 + index for index in range(len(monthly))]),
        _frame("GDPC1", quarterly, [22000, 22200, 22400, 22600, 22900, 23100, 23300, 23600]),
        _frame("UNRATE", monthly, [3.5 + (index % 5) / 10 for index in range(len(monthly))]),
    ]
    write_snapshot(
        path,
        pd.concat(frames, ignore_index=True),
        {
            "extraction_date": AS_OF,
            "snapshot_kind": "demo-fixture",
            "source": "synthetic demo fixture; not FRED observations",
            "warning": "Do not use these values as financial evidence.",
        },
    )


def run_demo(snapshot: Path) -> list[dict]:
    """Run five questions through the shared Macro handle and return summaries."""

    ten_year = get_macro_observation("DGS10", as_of=AS_OF, snapshot=snapshot)[0]
    curve = treasury_curve(window="1y", as_of=AS_OF, snapshot=snapshot)
    cpi = macro_change("CPIAUCSL", comparison="yoy", as_of=AS_OF, snapshot=snapshot)[0]
    gdp = macro_change("GDPC1", comparison="qoq_annualized", as_of=AS_OF, snapshot=snapshot)[0]

    cases = [
        (
            "10-year Treasury level",
            Request("What is the 10-year Treasury yield?", (), AS_OF),
            _script(
                ("get_macro_observation", {"series": "DGS10"}),
                text=(
                    f"DGS10 was {ten_year['display']} for {ten_year['end']}, "
                    f"released {ten_year['release_date']}. 99.99"
                ),
            ),
        ),
        (
            "Treasury curve",
            Request("Is the 10-year minus 2-year curve inverted?", (), AS_OF),
            _script(
                ("treasury_curve", {"window": "1y"}),
                text=f"The DGS10-DGS2 spread was {curve[0]['display']}; its change was {curve[1]['display']}.",
            ),
        ),
        (
            "CPI year over year",
            Request("How much did CPI rise over the last year?", (), AS_OF),
            _script(
                ("macro_change", {"series": "CPIAUCSL", "comparison": "yoy"}),
                text=f"CPIAUCSL changed {cpi['display']} from {cpi['start']} to {cpi['end']}.",
            ),
        ),
        (
            "Real GDP quarter over quarter",
            Request("What was annualized real GDP growth in the latest quarter?", (), AS_OF),
            _script(
                ("macro_change", {"series": "GDPC1", "comparison": "qoq_annualized"}),
                text=f"GDPC1 quarterly annualized growth was {gdp['display']} through {gdp['end']}.",
            ),
        ),
        (
            "Macro to Quant boundary",
            Request("What is the rate-shock VaR of a SPY/TLT portfolio?", ("SPY", "TLT"), AS_OF),
            _script(
                ("report_gap", {"kind": "portfolio_math", "name": "rate-shock VaR"}),
                text="Macro does not calculate portfolio VaR; the coordinator must route this gap to Quant.",
            ),
        ),
    ]

    summaries = []
    for title, request, model in cases:
        result = handle(request, snapshot=snapshot, model=model)
        summaries.append(
            {
                "title": title,
                "question": request.question,
                "answer": result.text,
                "rows": [
                    {
                        key: row.get(key)
                        for key in (
                            "tool",
                            "series",
                            "metric",
                            "display",
                            "units",
                            "start",
                            "end",
                            "calculation",
                        )
                    }
                    for row in result.rows
                ],
                "citations": [asdict(citation) for citation in result.citations],
                "gaps": [asdict(gap) for gap in result.gaps],
            }
        )
    return summaries


def _frame(series: str, dates, values) -> pd.DataFrame:
    meta = SERIES[series]
    return pd.DataFrame(
        {
            "series": series,
            "date": dates,
            "value": values,
            "source": "DEMO_FIXTURE",
            "name": meta["name"],
            "frequency": meta["frequency"],
            "units": meta["units"],
        }
    )


def _script(*calls, text: str) -> ScriptedModel:
    turns = [ModelTurn(tool_calls=(ToolCall(name, arguments),)) for name, arguments in calls]
    return ScriptedModel(turns + [ModelTurn(text=text)])


def _print(summaries: list[dict], fixture: bool) -> None:
    label = "SYNTHETIC FIXTURE — NOT FINANCIAL DATA" if fixture else "LOCAL FRED SNAPSHOT"
    print(f"\nMACRO AGENT DEMO | {label}\n")
    for index, item in enumerate(summaries, start=1):
        print(f"{index}. {item['title']}")
        print(f"   Q: {item['question']}")
        print(f"   A: {item['answer']}")
        print(f"   rows: {json.dumps(item['rows'], default=str)}")
        print(f"   citations: {json.dumps(item['citations'], default=str)}")
        print(f"   gaps: {json.dumps(item['gaps'], default=str)}\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the Macro Agent end-to-end demo.")
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=None,
        help="directory containing observations.parquet; default uses a temporary synthetic fixture",
    )
    args = parser.parse_args(argv)
    if args.snapshot is not None:
        if not (args.snapshot / "observations.parquet").is_file():
            raise SystemExit(
                f"{args.snapshot}/observations.parquet not found. Run python -m agent.macro.ingest first."
            )
        _print(run_demo(args.snapshot), fixture=False)
        return
    with TemporaryDirectory(prefix="macro-agent-demo-") as directory:
        path = Path(directory)
        build_demo_snapshot(path)
        _print(run_demo(path), fixture=True)


if __name__ == "__main__":
    main()

