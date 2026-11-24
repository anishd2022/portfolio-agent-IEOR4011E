"""The repo-root script runs the same pipeline as LangGraph. No OpenAI call."""

import json

import pytest

from agent.contract import Citation, Gap, Result
from agent.coordinator.run import dispatch
from agent.coordinator.route import Route, Task
from agent.loop import ModelTurn
from ask_financial_agent import ask


@pytest.fixture(autouse=True)
def _no_models(monkeypatch):
    """Live runs call the content judge and the compiler. Tests turn both off."""
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")
    monkeypatch.setenv("VALIDATOR_JUDGE", "off")


class FakeModel:
    def __init__(self, text):
        self.text = text

    def complete(self, messages, tools):
        return ModelTurn(text=self.text)


def test_ask_prints_each_planned_agent_and_skips_the_rest(capsys):
    plan = {
        "reply": None,
        "plan": [
            {
                "agent": "fundamental",
                "question": "What was KO revenue for the latest annual period?",
                "tickers": ["KO"],
            },
            {
                "agent": "macro",
                "question": "Latest 10-year Treasury yield, as a level.",
                "tickers": ["KO"],
            },
        ],
    }
    calls = []
    outcome = ask(
        "What was KO's revenue, and what is the 10-year yield?",
        model=FakeModel(json.dumps(plan)),
        handlers=_handlers(calls),
    )
    out = capsys.readouterr().out
    assert [name for name, _ in calls] == ["fundamental", "macro"]
    assert calls[0][1].tickers == ("KO",)
    assert calls[1][1].tickers == ()
    assert "fundamental answer" in out and "macro answer" in out
    assert "quant" not in out
    assert set(outcome["results"]) == {"fundamental", "macro"}
    assert outcome["answer"]
    assert "fundamental answer" in outcome["answer"] and "macro answer" in outcome["answer"]


def test_a_follow_up_keeps_the_thread_and_prints_only_the_new_agent(capsys):
    plans = [
        '{"reply": "Which ticker should I evaluate?", "plan": []}',
        json.dumps({
            "reply": None,
            "plan": [{
                "agent": "quant",
                "question": "NVDA year-to-date return, window ytd.",
                "tickers": ["NVDA"],
            }],
        }),
    ]

    class Scripted:
        def complete(self, messages, tools):
            self.messages = messages
            return ModelTurn(text=plans.pop(0))

    model = Scripted()
    calls = []
    first = ask("Should I buy nvidia stock?", model=model, handlers=_handlers(calls), history=[])
    assert calls == []
    second = ask(
        "decide for yourself. whatever you think works best",
        model=model,
        handlers=_handlers(calls),
        history=first["history"],
    )
    out = capsys.readouterr().out
    assert [name for name, _ in calls] == ["quant"]
    assert calls[0][1].tickers == ("NVDA",)
    assert "Should I buy nvidia stock?" in model.messages[1]["content"]
    assert set(second["results"]) == {"quant"}
    assert "quant answer" in out
    assert second["answer"] == "quant answer"
    assert "fundamental answer" not in second["results"]["quant"]["text"]


def test_two_companies_for_one_agent_are_one_call(capsys):
    plan = {
        "reply": None,
        "plan": [
            {
                "agent": "fundamental",
                "question": "What was Microsoft's revenue for the latest annual period?",
                "tickers": ["MSFT"],
            },
            {
                "agent": "fundamental",
                "question": "What was Coca-Cola's revenue for the latest annual period?",
                "tickers": ["KO"],
            },
        ],
    }
    calls = []
    outcome = ask(
        "What was Microsoft's revenue last year? What about Coca-Cola's?",
        model=FakeModel(json.dumps(plan)),
        handlers=_handlers(calls),
    )
    out = capsys.readouterr().out
    assert [name for name, _ in calls] == ["fundamental"]
    assert calls[0][1].tickers == ("MSFT", "KO")
    assert "Microsoft" in calls[0][1].question and "Coca-Cola" in calls[0][1].question
    assert out.count("fundamental:") == 1
    assert "MSFT, KO" in out
    assert set(outcome["results"]) == {"fundamental"}


def test_a_pass_prints_the_compiled_answer(capsys):
    plan = {
        "reply": None,
        "plan": [{
            "agent": "fundamental",
            "question": "KO revenue for the latest annual period",
            "tickers": ["KO"],
        }],
    }
    outcome = ask(
        "What was Coca-Cola's revenue last year?",
        model=FakeModel(json.dumps(plan)),
        handlers=_handlers([]),
    )
    out = capsys.readouterr().out
    assert "fundamental answer" in out
    assert "verdict: pass" in out
    assert "Sent back:" not in out
    assert outcome["answer"] == "fundamental answer"


def test_a_content_failure_prints_sent_back_and_then_the_answer(capsys, monkeypatch):
    from agent.graph.graph import build_graph as real_build
    from agent.graph.validator import make_validator

    judge_calls = []

    def judge(question, plan, results):
        judge_calls.append(1)
        if len(judge_calls) == 1:
            return {"pass": False, "problems": [{"agent": "fundamental", "problem": "MSFT was asked for and is missing."}]}
        return {"pass": True}

    def build(**kwargs):
        kwargs["validate"] = make_validator(judge=judge)
        return real_build(**kwargs)

    monkeypatch.setattr("ask_financial_agent.build_graph", build)
    plan = {
        "reply": None,
        "plan": [{
            "agent": "fundamental",
            "question": "KO revenue for the latest annual period",
            "tickers": ["KO"],
        }],
    }
    ask(
        "What was Coca-Cola's revenue last year?",
        model=FakeModel(json.dumps(plan)),
        handlers=_handlers([]),
    )
    out = capsys.readouterr().out
    assert "Sent back:" in out
    assert "recheck fundamental: MSFT was asked for and is missing." in out
    assert "fundamental answer" in out
    assert "Agents called: fundamental" in out


def test_a_reply_prints_and_calls_no_agent(capsys):
    calls = []
    outcome = ask(
        "Give me a pasta recipe",
        model=FakeModel('{"reply": "I only answer finance questions.", "plan": []}'),
        handlers=_handlers(calls),
    )
    out = capsys.readouterr().out
    assert calls == []
    assert outcome["results"] == {}
    assert "I only answer finance questions." in out
    assert outcome.get("answer") in (None, "")
    assert "fundamental" not in out


def test_one_failing_agent_does_not_drop_the_other():
    def broken(request):
        raise TimeoutError("FRED did not respond")

    routed = Route(
        None,
        (
            Task("fundamental", "KO revenue for the latest annual period", ("KO",)),
            Task("macro", "Latest 10-year Treasury yield, as a level.", ()),
        ),
        "2026-11-15",
    )
    results = dispatch(routed, {"fundamental": _ok("fundamental"), "macro": broken})
    assert results["fundamental"].text == "fundamental answer"
    assert results["macro"].gaps == (Gap("agent_error", "macro"),)


def test_a_price_gap_comes_back_through_the_coordinator(capsys):
    plans = [
        json.dumps({
            "reply": None,
            "plan": [{
                "agent": "fundamental",
                "question": "KO diluted EPS for the latest annual period",
                "tickers": ["KO"],
            }],
        }),
        json.dumps({
            "reply": None,
            "plan": [{
                "agent": "quant",
                "question": "KO P/E using diluted EPS 2.5. Do not look it up.",
                "tickers": ["KO"],
            }],
        }),
    ]

    class Scripted:
        def complete(self, messages, tools):
            self.messages = messages
            return ModelTurn(text=plans.pop(0))

    calls = []

    def fundamental(request):
        calls.append(("fundamental", request))
        return Result(
            "Diluted EPS was 2.5.",
            ({"ticker": "KO", "concept": "eps_diluted", "value": 2.5},),
            (),
            (_citation("fundamental"),),
            (Gap("price", "KO last close for P/E"),),
        )

    def quant(request):
        calls.append(("quant", request))
        return Result(
            "The P/E is 20.",
            ({"ticker": "KO", "metric": "pe", "value": 20},),
            (),
            (_citation("quant"),),
            (),
        )

    model = Scripted()
    outcome = ask(
        "What is KO's P/E?",
        model=model,
        handlers={"fundamental": fundamental, "macro": _ok("macro"), "quant": quant},
    )
    out = capsys.readouterr().out
    assert [name for name, _ in calls] == ["fundamental", "quant"]
    assert "Feedback:" in model.messages[1]["content"]
    assert "price:" in out
    assert "Diluted EPS was 2.5." in outcome["answer"]
    assert "The P/E is 20." in outcome["answer"]


def _citation(name):
    return Citation(source=name, ticker="KO", date="2026-01-01", id=f"{name}-1")


def _ok(name):
    def handler(request):
        return Result(
            f"{name} answer",
            ({"metric": name, "display": "1"},),
            (),
            (_citation(name),),
            (),
        )
    return handler


def _handlers(calls):
    def make(name):
        def handler(request):
            calls.append((name, request))
            return _ok(name)(request)
        return handler
    return {name: make(name) for name in ("fundamental", "macro", "quant")}
