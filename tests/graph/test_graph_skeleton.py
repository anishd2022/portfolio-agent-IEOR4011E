"""The graph wiring, tested with fake agents and a fake coordinator. No model calls.

The validator checks. The compiler writes the answer. tests/graph/test_validator.py covers the checks.
"""

from agent.contract import Citation, Result
from agent.graph.compiler import make_compiler
from agent.graph.graph import ask, build_graph, mermaid
from agent.graph.state import AGENTS
from agent.graph.validator import make_validator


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
    for name in ("coordinator", "validator", "compiler", "record", *AGENTS):
        assert name in text


def test_a_pass_goes_to_the_compiler_and_not_back_to_the_coordinator():
    seen = []

    def coordinate(state):
        seen.append(list(state.get("feedback") or []))
        return {"plan": [{"agent": "quant", "question": "quant: return", "tickers": ["KO"]}], "feedback": []}

    graph = build_graph(coordinate=coordinate, handlers=_fake_handlers([]))
    state = ask("What did KO return?", graph=graph)
    assert len(seen) == 1
    assert state["answer"] == "quant answer"
    assert state["feedback"] == []
    assert state["revisions"] == 0


def test_a_content_failure_returns_to_the_coordinator_without_an_answer_yet():
    seen = []
    answers = ["First quant answer.", "Second quant answer."]

    def coordinate(state):
        seen.append(list(state.get("feedback") or []))
        return {"plan": [{"agent": "quant", "question": "quant: return", "tickers": ["KO"]}], "feedback": []}

    def quant(request):
        text = answers[min(len(seen) - 1, 1)]
        return Result(text, (), (), (), ())

    def judge(question, plan, results):
        if results["quant"]["text"].startswith("First"):
            return {"pass": False, "problems": [{"agent": "quant", "problem": "too thin"}]}
        return {"pass": True}

    handlers = _fake_handlers([])
    handlers["quant"] = quant
    graph = build_graph(coordinate=coordinate, handlers=handlers, validate=make_validator(judge=judge))
    state = ask("What did KO return?", graph=graph)
    assert len(seen) == 2
    assert seen[1][0].startswith("recheck quant:")
    assert state["answer"] == "Second quant answer."


def test_the_compiler_never_calls_the_coordinator():
    seen = []
    drafts = ["about 12% a year.", "SPY returned 11.24%."]
    calls = []

    def compose(question, kept, sources, notes, rejected):
        calls.append(rejected)
        return drafts[len(calls) - 1]

    def coordinate(state):
        seen.append(1)
        return {"plan": [{"agent": "quant", "question": "SPY return", "tickers": ["SPY"]}], "feedback": []}

    def quant(request):
        return Result(
            "SPY returned 11.24%.",
            ({"metric": "total_return", "value": 0.1124, "display": "11.24%"},),
            (),
            (Citation("price", "SPY", "2026-11-10", "snap"),),
            (),
        )

    handlers = {name: (quant if name == "quant" else (lambda request: Result("", (), (), (), ()))) for name in AGENTS}
    graph = build_graph(
        coordinate=coordinate,
        handlers=handlers,
        compiler=make_compiler(compose=compose),
    )
    state = ask("What did SPY return over the last year?", as_of="2026-11-10", graph=graph)
    assert len(seen) == 1
    assert len(calls) == 2
    assert state["answer"] == "SPY returned 11.24%."
    assert state["feedback"] == []


def test_a_first_round_reply_skips_the_validator_and_the_compiler():
    calls = []
    graph = build_graph(
        coordinate=lambda state: {"reply": "I only answer finance questions."},
        handlers=_fake_handlers(calls),
    )
    state = ask("Give me a pasta recipe", graph=graph)
    assert calls == []
    assert state["reply"] == "I only answer finance questions."
    assert state.get("answer") is None
    assert "validation" not in state


def test_the_diagram_names_the_compiler_and_not_a_path_back():
    text = mermaid()
    assert "compiler" in text
    assert "compiler --> coordinator" not in text
    assert "compiler -.-> coordinator" not in text
