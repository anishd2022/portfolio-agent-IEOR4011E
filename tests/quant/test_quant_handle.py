"""Quant handle copies rows, citations, and gaps from the tools, and keeps only tool numbers."""

from agent.contract import Gap, Request, Result
from agent.graph.graph import ask, build_graph
from agent.loop import ModelTurn, ScriptedModel, ToolCall
from agent.quant.handle import handle
from agent.quant.tools.portfolio import portfolio_risk

AS_OF = "2024-12-31"


def _script(*calls, text="done"):
    turns = [ModelTurn(tool_calls=(ToolCall(name, args),)) for name, args in calls]
    return ScriptedModel(turns + [ModelTurn(text=text)])


def test_var_answer_keeps_the_tool_number_and_drops_an_invented_one(snapshot):
    weights = {"AAA": 0.6, "BBB": 0.4}
    var = next(r for r in portfolio_risk(weights, "5y", as_of=AS_OF, snapshot=snapshot)
               if r["metric"] == "var" and r["method"] == "historical")
    result = handle(
        Request("What is the 1-day 95% VaR of 60/40 AAA/BBB?", ("AAA", "BBB"), AS_OF),
        snapshot=snapshot,
        model=_script(("portfolio_risk", {"weights": weights}),
                      text=f"The historical VaR is {var['display']}. I would guess 7.77%."),
    )
    assert var["display"] in result.text
    assert "7.77%" in result.text
    assert any(c.source == "price" and c.ticker == "PORTFOLIO" and c.concept == "var (historical)"
               for c in result.citations)
    assert all(c.id == "quant-snapshot@2025-07-01" for c in result.citations)
    assert result.passages == ()


def test_missing_weights_become_a_user_input_gap_and_no_risk_number(snapshot):
    result = handle(
        Request("Is my portfolio risky?", ("AAA",), AS_OF),
        snapshot=snapshot,
        model=_script(("report_gap", {"kind": "user_input", "name": "weights"}), text="Please give the weights."),
    )
    assert result.gaps == (Gap("user_input", "weights"),)
    assert result.rows == ()


def test_a_position_not_on_the_request_is_refused(snapshot):
    result = handle(
        Request("What is AAA's Sharpe?", ("AAA",), AS_OF),
        snapshot=snapshot,
        model=_script(("return_stats", {"tickers": ["BBB"]})),
    )
    assert result.rows == ()


def test_a_benchmark_need_not_be_a_position(snapshot):
    result = handle(
        Request("What is AAA's beta?", ("AAA",), AS_OF),
        snapshot=snapshot,
        model=_script(("return_stats", {"tickers": ["AAA"], "benchmark": "SPY"})),
    )
    assert any(r["metric"] == "beta" and r["benchmark"] == "SPY" for r in result.rows)


def test_pe_without_eps_records_a_filing_gap(snapshot):
    result = handle(
        Request("What is AAA's P/E?", ("AAA",), AS_OF),
        snapshot=snapshot,
        model=_script(("compute_multiple", {"ticker": "AAA", "multiple": "pe"}),
                      ("report_gap", {"kind": "filing", "name": "AAA"})),
    )
    assert result.gaps == (Gap("filing", "AAA"),)
    assert not any(r["metric"] == "pe" for r in result.rows)


def test_rows_are_tagged_with_the_tool_that_made_them(snapshot):
    result = handle(
        Request("Correlation of AAA and BBB?", ("AAA", "BBB"), AS_OF),
        snapshot=snapshot,
        model=_script(("correlation", {"tickers": ["AAA", "BBB"]})),
    )
    assert {r["tool"] for r in result.rows} == {"correlation"}


def test_rate_sensitivity_tool_result_and_both_snapshot_citations_survive_handle(
    snapshot, rate_macro_snapshot
):
    result = handle(
        Request("Estimate KO's response to a 100 bp increase in the 10-year yield.", ("AAA",), AS_OF),
        snapshot=snapshot,
        macro_snapshot=rate_macro_snapshot,
        model=_script(("rate_sensitivity", {
            "tickers": ["AAA"], "shock_bps": 100, "window": "5y",
        })),
    )
    row = next(row for row in result.rows if row["metric"] == "estimated_weekly_return_impact")
    assert row["found"]
    assert row["tool"] == "rate_sensitivity"
    assert {citation.source for citation in result.citations} == {"price", "FRED"}
    assert any(citation.ticker == "DGS10" for citation in result.citations)


def test_rate_sensitivity_runs_inside_the_compiled_langgraph_pipeline(snapshot, rate_macro_snapshot):
    def coordinate(state):
        return {
            "reply": None,
            "plan": [
                {"agent": "macro", "question": "Retrieve DGS10 yield context.", "tickers": []},
                {"agent": "quant", "question": "Estimate AAA weekly sensitivity to +100 bp DGS10.", "tickers": ["AAA"]},
            ],
        }

    def quant(request):
        return handle(
            request,
            snapshot=snapshot,
            macro_snapshot=rate_macro_snapshot,
            model=_script(("rate_sensitivity", {
                "tickers": ["AAA"], "shock_bps": 100, "window": "5y",
            })),
        )

    def macro(request):
        return Result("Macro returned DGS10 context.", (), (), (), ())

    def unused(request):
        raise AssertionError("the fundamental agent was not requested")

    graph = build_graph(coordinate=coordinate, handlers={"fundamental": unused, "macro": macro, "quant": quant})
    state = ask("How would AAA respond to a 100 bp Treasury yield increase?", tickers=("AAA",),
                as_of=AS_OF, graph=graph)

    assert set(state["results"]) == {"macro", "quant"}
    quant_result = state["results"]["quant"]
    assert any(row["metric"] == "estimated_weekly_return_impact" and row["found"]
               for row in quant_result["rows"])
    assert {citation["source"] for citation in quant_result["citations"]} == {"price", "FRED"}
