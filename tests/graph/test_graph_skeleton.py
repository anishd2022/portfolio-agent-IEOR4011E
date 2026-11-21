"""The graph wiring, tested with fake agents and a fake coordinator. No model calls.

The validator checks the results and writes the answer; tests/graph/test_validator.py covers its checks.
"""

from agent.contract import Citation, Result
from agent.graph.graph import ask, build_graph, mermaid
from agent.graph.state import AGENTS


def _result(name, gaps=()):
    return Result(
        text=f"{name} answer",
        rows=({"metric": f"{name}_metric", "value": 1.0},),
        passages=(),
        citations=(Citation(source=name, ticker="KO", date="2026-01-01", id=f"{name}-1"),),
        gaps=tuple(gaps),
    )


def _fake_handlers(calls):
    def make(name):
        def handler(request):
            calls.append((name, request))
            return _result(name)
        return handler
    return {name: make(name) for name in AGENTS}


def _plan(*agents):
    def coordinate(state):
        return {"plan": [{"agent": a, "question": f"{a}: {state['question']}", "tickers": ["KO"]} for a in agents]}
    return coordinate


def test_only_the_planned_agent_runs():
    calls = []
    graph = build_graph(coordinate=_plan("fundamental"), handlers=_fake_handlers(calls))
    state = ask("What was Coca-Cola's revenue?", graph=graph)
    assert [name for name, _ in calls] == ["fundamental"]
    assert set(state["results"]) == {"fundamental"}
    assert state["results"]["fundamental"]["text"] == "fundamental answer"
    assert state["answer"] == "fundamental answer"


def test_two_agents_each_keep_their_own_result():
    calls = []
    graph = build_graph(coordinate=_plan("fundamental", "quant"), handlers=_fake_handlers(calls))
    state = ask("Coke revenue vs stock return", graph=graph)
    assert set(state["results"]) == {"fundamental", "quant"}
    assert state["results"]["fundamental"]["text"] == "fundamental answer"
    assert state["results"]["quant"]["text"] == "quant answer"
    assert "fundamental answer" in state["answer"] and "quant answer" in state["answer"]


def test_the_sub_question_tickers_and_as_of_reach_the_agent():
    calls = []
    graph = build_graph(coordinate=_plan("macro"), handlers=_fake_handlers(calls))
    ask("10-year yield?", as_of="2026-11-01", graph=graph)
    (_, request), = calls
    assert request.question == "macro: 10-year yield?"
    assert request.tickers == ("KO",)
    assert request.as_of == "2026-11-01"


def test_a_coordinator_reply_ends_the_run_without_calling_agents():
    calls = []
    graph = build_graph(
        coordinate=lambda state: {"reply": "I only answer finance questions."},
        handlers=_fake_handlers(calls),
    )
    state = ask("Give me a pasta recipe", graph=graph)
    assert calls == []
    assert state["reply"] == "I only answer finance questions."
    assert state.get("answer") is None


def test_a_failing_agent_becomes_a_gap_and_the_others_still_answer():
    calls = []
    handlers = _fake_handlers(calls)

    def broken(request):
        raise TimeoutError("FRED did not respond")

    handlers["macro"] = broken
    graph = build_graph(coordinate=_plan("fundamental", "macro"), handlers=handlers)
    state = ask("Coke and rates", graph=graph)
    assert state["results"]["macro"]["gaps"] == [{"kind": "agent_error", "name": "macro"}]
    assert state["results"]["fundamental"]["text"] == "fundamental answer"


def test_the_diagram_names_the_coordinator_the_agents_and_the_validator():
    text = mermaid()
    for name in ("coordinator", "validator", "record", *AGENTS):
        assert name in text
