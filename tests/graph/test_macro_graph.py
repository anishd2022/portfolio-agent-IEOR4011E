"""Macro-only Studio graph and central-pipeline adapter tests. No OpenAI call."""

from datetime import date
from pathlib import Path

from agent.contract import Citation, Gap, Request, Result
from agent.graph import macro_graph as macro_graph_module
from agent.graph.nodes import make_agent_node
from agent.loop import ModelTurn, ScriptedModel, ToolCall
from agent.macro.handle import handle as real_macro_handle
from agent.macro.tools.series import get_macro_observation

ROOT = Path(__file__).resolve().parents[2]
REAL_SNAPSHOT = ROOT / "data" / "macro"


def test_macro_graph_node_keeps_point_in_time_rows_and_citations(monkeypatch):
    calls = []

    def fake_handle(request, snapshot=None, *, model=None):
        calls.append(request)
        return Result(
            text="DGS10 was 4.98%.",
            rows=(
                {
                    "series": "DGS10",
                    "metric": "level",
                    "display": "4.98%",
                    "observation_date": "2026-11-10",
                    "release_date": "2026-11-12",
                    "found": True,
                },
            ),
            passages=(),
            citations=(
                Citation(
                    source="fred",
                    ticker="DGS10",
                    date="2026-11-10",
                    id="DGS10@2026-11-10",
                ),
            ),
            gaps=(),
        )

    monkeypatch.setattr(macro_graph_module, "handle", fake_handle)
    state = macro_graph_module.run_macro({"question": "What is the 10-year yield?"})

    assert calls[0] == Request("What is the 10-year yield?", (), date.today().isoformat())
    assert state["as_of_used"] == date.today().isoformat()
    assert state["as_of"] is None  # cleared so it does not stick to the next Studio run
    assert state["rows"][0]["release_date"] == "2026-11-12"
    assert state["citations"][0]["id"] == "DGS10@2026-11-10"
    assert state["gaps"] == []


def test_macro_graph_reports_a_typed_portfolio_math_gap(monkeypatch):
    def fake_handle(request, snapshot=None, *, model=None):
        return Result(
            text="Quant must calculate portfolio VaR.",
            rows=(),
            passages=(),
            citations=(),
            gaps=(Gap("portfolio_math", "rate-shock VaR"),),
        )

    monkeypatch.setattr(macro_graph_module, "handle", fake_handle)
    state = macro_graph_module.run_macro(
        {"question": "What is the rate-shock VaR of SPY and TLT?"}
    )
    assert state["gaps"] == [{"kind": "portfolio_math", "name": "rate-shock VaR"}]


def test_compiled_macro_graph_is_importable():
    assert macro_graph_module.macro_graph is not None


def test_compiled_macro_graph_runs_the_real_point_in_time_snapshot(monkeypatch):
    as_of = date.today().isoformat()
    row = get_macro_observation("DGS10", as_of=as_of, snapshot=REAL_SNAPSHOT)[0]
    scripted_model = ScriptedModel(
        [
            ModelTurn(tool_calls=(ToolCall("get_macro_observation", {"series": "DGS10"}),)),
            ModelTurn(
                text=(
                    f"DGS10 was {row['display']} for {row['end']}, "
                    f"released {row['release_date']}."
                )
            ),
        ]
    )

    def scripted_handle(request, snapshot=None, *, model=None):
        return real_macro_handle(request, snapshot=REAL_SNAPSHOT, model=scripted_model)

    monkeypatch.setattr(macro_graph_module, "handle", scripted_handle)
    state = macro_graph_module.macro_graph.invoke(
        {"question": "What is the latest 10-year Treasury yield?"}
    )

    assert state["rows"][0]["availability_source"] == "FRED/ALFRED vintage interval"
    assert state["rows"][0]["release_date"] <= state["as_of_used"]
    assert state["citations"][0]["id"] == f"DGS10@{state['rows'][0]['end']}"


def test_central_pipeline_macro_node_reuses_pipeline_result_shape():
    calls = []

    def handler(request):
        calls.append(request)
        return Result(
            text="macro answer",
            rows=({"series": "DGS10", "metric": "level", "value": 4.0},),
            passages=(),
            citations=(),
            gaps=(),
        )

    node = make_agent_node("macro", handler)
    update = node(
        {
            "task": {"agent": "macro", "question": "10-year yield?", "tickers": []},
            "as_of": "2026-11-10",
        }
    )

    assert calls == [Request("10-year yield?", (), "2026-11-10")]
    assert update["results"]["macro"]["text"] == "macro answer"
    assert update["results"]["macro"]["rows"][0]["series"] == "DGS10"
