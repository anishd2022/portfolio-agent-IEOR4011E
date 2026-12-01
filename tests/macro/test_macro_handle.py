"""Macro handle copies tool evidence and removes invented numbers."""

import json

from agent.contract import Gap, Request
from agent.loop import ModelTurn, ScriptedModel, ToolCall
from agent.macro.handle import handle
from agent.macro.store.snapshot import read_manifest
from agent.macro.tools.series import get_macro_observation

AS_OF = "2024-12-31"


def _script(*calls, text="done"):
    turns = [ModelTurn(tool_calls=(ToolCall(name, args),)) for name, args in calls]
    return ScriptedModel(turns + [ModelTurn(text=text)])


def test_yield_answer_keeps_tool_number_drops_invention_and_cites_fred(macro_snapshot):
    row = get_macro_observation("DGS10", as_of=AS_OF, snapshot=macro_snapshot)[0]
    result = handle(
        Request("What is the 10-year Treasury yield?", (), AS_OF),
        snapshot=macro_snapshot,
        model=_script(
            ("get_macro_observation", {"series": "DGS10"}),
            text=f"The yield is {row['display']}. I would guess 99.99%.",
        ),
    )
    assert row["display"] in result.text
    assert "99.99%" in result.text
    assert result.rows[0]["tool"] == "get_macro_observation"
    assert result.citations[0].source == "fred"
    assert result.citations[0].ticker == "DGS10"
    assert result.citations[0].id == f"DGS10@{row['end']}"
    assert result.passages == ()


def test_curve_result_has_citations_for_both_input_series(macro_snapshot):
    result = handle(
        Request("Is the yield curve inverted?", (), AS_OF),
        snapshot=macro_snapshot,
        model=_script(("treasury_curve", {"window": "1y"})),
    )
    assert {citation.ticker for citation in result.citations} == {"DGS10", "DGS2"}
    assert {row["metric"] for row in result.rows} == {"yield_curve_spread", "yield_curve_change"}


def test_portfolio_math_is_a_typed_gap(macro_snapshot):
    result = handle(
        Request("What is the rate-shock VaR of SPY and TLT?", ("SPY", "TLT"), AS_OF),
        snapshot=macro_snapshot,
        model=_script(
            ("report_gap", {"kind": "portfolio_math", "name": "rate-shock VaR"}),
            text="Quant must calculate this.",
        ),
    )
    assert result.gaps == (Gap("portfolio_math", "rate-shock VaR"),)
    assert result.rows == ()
    assert result.citations == ()


def test_macro_does_not_call_other_subagents(macro_snapshot):
    result = handle(
        Request("What is GDP growth?", (), AS_OF),
        snapshot=macro_snapshot,
        model=_script(("fundamental", {}), ("quant", {})),
    )
    assert result.rows == ()
    assert result.citations == ()


def test_handle_includes_snapshot_vintage_boundaries_in_model_context(macro_snapshot):
    manifest = read_manifest(macro_snapshot)
    manifest["point_in_time"] = {
        "series_coverage": {
            "SOFR": {"vintage_start": "2019-01-01", "vintage_end": "2026-12-01"}
        }
    }
    (macro_snapshot / "manifest.json").write_text(json.dumps(manifest))
    model = ScriptedModel([ModelTurn(text="No point-in-time SOFR is available for 2018.")])

    handle(
        Request("What was SOFR using only information available in 2018?", (), "2018-12-31"),
        snapshot=macro_snapshot,
        model=model,
    )

    system = model.seen[0][0]["content"]
    assert "SOFR: 2019-01-01 through 2026-12-01" in system
    assert "Do not use a later vintage" in system

