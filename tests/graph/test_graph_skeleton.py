"""The graph wiring, tested with fake agents, coordinator, and validator. No model calls."""

from agent.contract import Citation, Gap, Result
from agent.graph.coordinator import coordinate as placeholder_coordinate
from agent.graph.graph import ask, build_graph, mermaid
from agent.graph.state import AGENTS, MAX_REVISIONS
from agent.graph.validator import validate as placeholder_validate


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
    graph = build_graph(coordinate=_plan("fundamental"), validate=placeholder_validate, handlers=_fake_handlers(calls))
    state = ask("What was Coca-Cola's revenue?", graph=graph)
    assert [name for name, _ in calls] == ["fundamental"]
    assert set(state["results"]) == {"fundamental"}
    assert "fundamental answer" in state["answer"]


def test_two_agents_run_and_both_reach_the_validator():
    calls = []
    seen = {}

    def validate(state):
        seen["agents"] = set(state["results"])
        return placeholder_validate(state)

    graph = build_graph(coordinate=_plan("fundamental", "quant"), validate=validate, handlers=_fake_handlers(calls))
    state = ask("Coke revenue vs stock return", graph=graph)
    assert seen["agents"] == {"fundamental", "quant"}
    assert len(state["answer_rows"]) == 2
    assert len(state["citations"]) == 2


def test_the_sub_question_tickers_and_as_of_reach_the_agent():
    calls = []
    graph = build_graph(coordinate=_plan("macro"), validate=placeholder_validate, handlers=_fake_handlers(calls))
    ask("10-year yield?", as_of="2026-11-01", graph=graph)
    (_, request), = calls
    assert request.question == "macro: 10-year yield?"
    assert request.tickers == ("KO",)
    assert request.as_of == "2026-11-01"


def test_a_coordinator_reply_ends_the_run_without_calling_agents():
    calls = []
    graph = build_graph(
        coordinate=lambda state: {"reply": "I only answer finance questions."},
        validate=placeholder_validate,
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
    graph = build_graph(coordinate=_plan("fundamental", "macro"), validate=placeholder_validate, handlers=handlers)
    state = ask("Coke and rates", graph=graph)
    assert state["results"]["macro"].gaps == (Gap("agent_error", "macro"),)
    assert "fundamental answer" in state["answer"]
    assert "Still missing: macro: agent_error" in state["answer"]


def test_revision_rounds_stop_at_the_cap():
    calls = []
    rounds = []

    def coordinate(state):
        rounds.append(list(state.get("feedback") or []))
        return {"plan": [{"agent": "quant", "question": "price for KO", "tickers": ["KO"]}], "feedback": []}

    def always_revise(state):
        n = state.get("revisions", 0)
        if n >= MAX_REVISIONS:
            return {"answer": "Final answer; still missing the KO price."}
        return {"feedback": ["price for KO"], "revisions": n + 1}

    graph = build_graph(coordinate=coordinate, validate=always_revise, handlers=_fake_handlers(calls))
    state = ask("P/E for KO", graph=graph)
    assert len(calls) == MAX_REVISIONS + 1          # first pass + 2 revisions
    assert rounds[1:] == [["price for KO"]] * MAX_REVISIONS
    assert state["revisions"] == MAX_REVISIONS
    assert state["answer"].startswith("Final answer")


def test_the_placeholder_coordinator_sends_the_question_to_every_agent():
    out = placeholder_coordinate({"question": "Is KO risky?", "tickers": ["KO"]})
    assert [task["agent"] for task in out["plan"]] == list(AGENTS)
    assert all(task["tickers"] == ["KO"] for task in out["plan"])


def test_the_diagram_names_every_step():
    text = mermaid()
    for name in ("coordinator", *AGENTS, "validator"):
        assert name in text
