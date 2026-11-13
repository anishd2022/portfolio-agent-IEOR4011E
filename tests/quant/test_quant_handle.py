"""Quant handle copies rows, citations, and gaps from the tools, and keeps only tool numbers."""

from agent.contract import Gap, Request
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
    assert "7.77% [unverified]" in result.text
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
