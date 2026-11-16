"""The repo-root script routes through the coordinator and prints each agent. No OpenAI call."""

import json

from agent.contract import Gap, Result
from agent.coordinator.run import dispatch
from agent.coordinator.route import Route, Task
from agent.loop import ModelTurn
from ask_financial_agent import ask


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
    assert "[fundamental]" in out and "fundamental answer" in out
    assert "[macro]" in out and "macro answer" in out
    assert "[quant]" not in out
    assert set(outcome["results"]) == {"fundamental", "macro"}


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
    assert "fundamental answer" not in second["results"]["quant"].text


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
    assert "[fundamental]" not in out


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


def _ok(name):
    def handler(request):
        return Result(f"{name} answer", ({"metric": name, "display": "1"},), (), (), ())
    return handler


def _handlers(calls):
    def make(name):
        def handler(request):
            calls.append((name, request))
            return _ok(name)(request)
        return handler
    return {name: make(name) for name in ("fundamental", "macro", "quant")}
