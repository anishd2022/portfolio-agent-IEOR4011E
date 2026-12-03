"""Coordinator routing with a fake model. No OpenAI call."""

import json

from agent.contract import Citation, Result
from agent.graph.coordinator import coordinate
from agent.graph.graph import ask, build_graph
from agent.graph.resolve import resolve
from agent.graph.state import AGENTS
from agent.loop import ModelTurn


class FakeModel:
    def __init__(self, text):
        self.text = text
        self.seen = []

    def complete(self, messages, tools):
        self.seen.append(messages)
        return ModelTurn(text=self.text)


def _symbols(question):
    return [symbol for _, symbol in resolve(question).pairs]


def test_resolver_names_and_exact_symbols():
    assert _symbols("What was Coca-Cola's revenue last year?") == ["KO"]
    assert _symbols("What is KO's return this year?") == ["KO"]
    assert _symbols("What was JP Morgan's revenue?") == ["JPM"]
    assert _symbols("What is the price of SPY?") == ["SPY"]
    assert _symbols("What is the price of Gold?") == ["Gold"]
    assert "GLD" not in _symbols("What is the price of Gold?")
    assert _symbols("what is ko's return") == []


def test_a_dotted_name_stays_unresolved():
    found = resolve("What was J.P. Morgan's revenue?")
    assert found.pairs == ()
    assert "J.P. Morgan" in found.unresolved
    assert "JPM" not in found.unresolved


def test_a_reply_stops_the_graph_without_calling_agents():
    calls = []
    fake = FakeModel('{"reply": "I only answer finance questions.", "plan": []}')
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
    )
    state = ask("Give me a pasta recipe", graph=graph)
    assert calls == []
    assert state["reply"] == "I only answer finance questions."
    assert state.get("answer") is None


def test_one_task_reaches_only_that_agent():
    calls = []
    plan = {
        "reply": None,
        "plan": [{
            "agent": "fundamental",
            "question": "What was KO revenue for the latest annual period?",
            "tickers": ["KO"],
        }],
    }
    fake = FakeModel(json.dumps(plan))
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
    )
    state = ask("What was Coca-Cola's revenue last year?", graph=graph)
    assert [name for name, _ in calls] == ["fundamental"]
    _, request = calls[0]
    assert request.question == "What was KO revenue for the latest annual period?"
    assert request.tickers == ("KO",)
    assert set(state["results"]) == {"fundamental"}


def test_two_agents_get_different_questions_and_macro_gets_no_tickers():
    calls = []
    plan = {
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "KO revenue for the latest annual period", "tickers": ["KO"]},
            {"agent": "macro", "question": "Latest 10-year Treasury yield, as a level.", "tickers": ["KO"]},
        ],
    }
    fake = FakeModel(json.dumps(plan))
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
    )
    ask("What was KO's revenue, and what is the 10-year yield?", graph=graph)
    questions = {name: request.question for name, request in calls}
    assert set(questions) == {"fundamental", "macro"}
    assert questions["fundamental"] != questions["macro"]
    assert dict(calls)["macro"].tickers == ()


def test_two_tasks_for_one_agent_become_one_task_with_both_companies():
    raw = json.dumps({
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
    })
    out = coordinate(
        {"question": "What was Microsoft's revenue last year? What about Coca-Cola's?"},
        model=FakeModel(raw),
    )
    assert out["plan"] == [{
        "agent": "fundamental",
        "question": (
            "What was Microsoft's revenue for the latest annual period? "
            "What was Coca-Cola's revenue for the latest annual period?"
        ),
        "tickers": ["MSFT", "KO"],
    }]


def test_the_graph_runs_one_agent_once_when_the_plan_lists_it_twice():
    calls = []
    graph = build_graph(
        coordinate=lambda state: {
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
        },
        handlers=_handlers(calls),
    )
    ask("What was Microsoft's revenue last year? What about Coca-Cola's?", graph=graph)
    assert [name for name, _ in calls] == ["fundamental"]
    _, request = calls[0]
    assert request.tickers == ("MSFT", "KO")
    assert "Microsoft" in request.question and "Coca-Cola" in request.question


def test_an_unknown_agent_and_a_bad_ticker_are_dropped():
    raw = json.dumps({
        "reply": None,
        "plan": [
            {"agent": "weather", "question": "nope", "tickers": []},
            {"agent": "fundamental", "question": "KO revenue for the latest annual period", "tickers": ["KO", "NOPE"]},
        ],
    })
    out = coordinate({"question": "What was Coca-Cola's revenue?"}, model=FakeModel(raw))
    assert out["plan"] == [{
        "agent": "fundamental",
        "question": "KO revenue for the latest annual period",
        "tickers": ["KO"],
    }]


def test_a_plan_with_no_allowed_agent_becomes_a_reply():
    raw = '{"reply": null, "plan": [{"agent": "weather", "question": "nope", "tickers": []}]}'
    out = coordinate({"question": "What was Coca-Cola's revenue?"}, model=FakeModel(raw))
    assert out["plan"] == []
    assert out["reply"] == "The question could not be routed."


def test_unreadable_json_does_not_call_an_agent():
    calls = []
    fake = FakeModel("I think fundamental should look at KO.")
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
    )
    state = ask("What was Coca-Cola's revenue?", graph=graph)
    assert calls == []
    assert state["reply"] == "The route could not be read."


def test_the_user_message_names_a_resolved_ticker_and_hides_a_miss():
    fake = FakeModel('{"reply": "Please say JPMorgan or JPM.", "plan": []}')
    coordinate({"question": "What was J.P. Morgan's revenue?"}, model=fake)
    message = fake.seen[0][1]["content"]
    assert "Resolved:" in message
    assert "Unresolved: J.P. Morgan" in message
    assert "JPM" not in message


def test_company_investment_comparison_loads_cross_agent_playbook():
    plan = {
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "Compare KO and PEP filings.", "tickers": ["KO", "PEP"]},
            {"agent": "quant", "question": "Compare KO and PEP one-year risk/return.", "tickers": ["KO", "PEP"]},
            {"agent": "macro", "question": "Compare one-year real yield and inflation compensation changes.", "tickers": []},
        ],
    }
    fake = FakeModel(json.dumps(plan))

    out = coordinate({"question": "Compare KO and PEP as defensive investments."}, model=fake)

    system = fake.seen[0][0]["content"]
    assert "Cross-agent investment review playbook" in system
    assert "Macro rates provide context" in system
    assert [task["agent"] for task in out["plan"]] == ["fundamental", "quant", "macro"]
    assert out["plan"][2]["tickers"] == []


def test_single_company_statement_question_does_not_load_investment_playbook():
    plan = {
        "reply": None,
        "plan": [{
            "agent": "fundamental",
            "question": "KO revenue for the latest annual period",
            "tickers": ["KO"],
        }],
    }
    fake = FakeModel(json.dumps(plan))

    coordinate({"question": "What was KO's latest annual revenue?"}, model=fake)

    system = fake.seen[0][0]["content"]
    assert "Cross-agent investment review playbook" not in system


def test_a_revision_sends_the_eps_to_quant_and_does_not_call_fundamental_again():
    calls = []
    fake = FakeModel('{"reply": "should not be asked", "plan": []}')

    def quant(request):
        calls.append(("quant", request))
        return Result(
            "The P/E is 16.89.",
            ({"ticker": "AAPL", "metric": "pe", "value": 16.89, "display": "16.89"},),
            (),
            (Citation("price", "AAPL", "2026-11-16", "snap"),),
            (),
        )

    handlers = _handlers(calls)
    handlers["quant"] = quant
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=handlers,
    )
    graph.invoke({
        "question": "What is Apple's P/E?",
        "revisions": 1,
        "feedback": ["filing figure eps_diluted is in the fundamental result; quant should compute the P/E"],
        "results": {
            "fundamental": {
                "text": "Diluted EPS is 6.42.",
                "rows": [{"ticker": "AAPL", "concept": "eps_diluted", "value": 6.42, "display": "6.42"}],
                "passages": [],
                "citations": [{"source": "filing", "ticker": "AAPL", "date": "2025-10-31", "id": "0000320193-25-000079"}],
                "gaps": [],
            }
        },
    })
    assert fake.seen == []
    assert [name for name, _ in calls] == ["quant"]
    assert calls[0][1].tickers == ("AAPL",)
    assert "6.42" in calls[0][1].question


def test_a_multiple_with_no_price_gap_still_reaches_quant():
    """The specialist answers the EPS sub-question and reports no gap. Quant still runs."""
    calls = []
    plans = [
        json.dumps({
            "reply": None,
            "plan": [{
                "agent": "fundamental",
                "question": "What was JPM diluted EPS for the latest annual period?",
                "tickers": ["JPM"],
            }],
        }),
        json.dumps({"reply": "The P/E cannot be computed.", "plan": []}),
    ]

    class Scripted:
        def __init__(self):
            self.seen = []

        def complete(self, messages, tools):
            self.seen.append(messages)
            return ModelTurn(text=plans.pop(0))

    def fundamental(request):
        calls.append(("fundamental", request))
        return Result(
            "Diluted EPS is 20.02.",
            ({"ticker": "JPM", "concept": "eps_diluted", "value": 20.02, "display": "20.02",
              "period_end": "2025-12-31", "found": True},),
            (),
            (Citation("filing", "JPM", "2026-02-13", "jpm-10k"),),
            (),
        )

    def quant(request):
        calls.append(("quant", request))
        return Result(
            "The P/E is 16.89.",
            ({"ticker": "JPM", "metric": "pe", "value": 16.89, "display": "16.89"},),
            (),
            (Citation("price", "JPM", "2026-11-16", "prices"),),
            (),
        )

    model = Scripted()
    handlers = _handlers(calls)
    handlers["fundamental"] = fundamental
    handlers["quant"] = quant
    graph = build_graph(coordinate=lambda state: coordinate(state, model=model), handlers=handlers)
    state = graph.invoke({"question": "What is JPMorgan's P/E ratio?", "revisions": 0})
    assert len(model.seen) == 1
    assert [name for name, _ in calls] == ["fundamental", "quant"]
    assert "20.02" in calls[1][1].question
    assert calls[1][1].tickers == ("JPM",)
    assert "16.89" in state["answer"]
    assert "20.02" in state["answer"]


def test_a_new_question_drops_the_previous_answer():
    calls = []
    plan = {
        "reply": None,
        "plan": [{
            "agent": "quant",
            "question": "Has NVDA been trending up, window ytd?",
            "tickers": ["NVDA"],
        }],
    }
    fake = FakeModel(json.dumps(plan))
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
    )
    state = graph.invoke({
        "question": "Has NVIDIA been trending up recently?",
        "revisions": 0,
        "answer": "[fundamental] Coca-Cola revenue was 47 billion.",
        "feedback": ["look up KO again"],
        "results": {
            "fundamental": {
                "text": "Coca-Cola revenue was 47 billion.",
                "rows": [],
                "passages": [],
                "citations": [],
                "gaps": [],
            }
        },
    })
    message = fake.seen[0][1]["content"]
    assert "Prior results: none" in message
    assert "Feedback: none" in message
    assert "Coca-Cola" not in message
    assert state["answer"] == "quant answer"
    assert "Coca-Cola" not in state["results"]["quant"]["text"]
    assert set(state["results"]) == {"quant"}


def test_the_next_question_keeps_the_conversation_and_drops_the_old_result():
    plans = [
        {
            "reply": None,
            "plan": [{
                "agent": "fundamental",
                "question": "What was KO revenue for the latest annual period?",
                "tickers": ["KO"],
            }],
        },
        {
            "reply": None,
            "plan": [{
                "agent": "quant",
                "question": "Has NVDA been trending up, window ytd?",
                "tickers": ["NVDA"],
            }],
        },
    ]

    class Scripted:
        def __init__(self):
            self.seen = []

        def complete(self, messages, tools):
            self.seen.append(messages)
            return ModelTurn(text=json.dumps(plans.pop(0)))

    model = Scripted()
    calls = []
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=model),
        handlers=_handlers(calls),
    )
    first = graph.invoke({"question": "What was Coca-Cola's revenue last year?", "revisions": 0})
    second = graph.invoke({
        "question": "Has NVIDIA been trending up recently?",
        "revisions": 0,
        "history": first["history"],
        "results": first["results"],
    })
    message = model.seen[1][1]["content"]
    assert "What was Coca-Cola's revenue last year?" in message
    assert "Prior results: none" in message
    assert [name for name, _ in calls] == ["fundamental", "quant"]
    assert set(second["results"]) == {"quant"}
    assert "Coca-Cola" not in second["results"]["quant"]["text"]
    assert [turn["question"] for turn in second["history"]] == [
        "What was Coca-Cola's revenue last year?",
        "Has NVIDIA been trending up recently?",
    ]


def test_a_follow_up_can_use_a_lowercase_name_from_earlier_in_the_thread():
    plan = {
        "reply": None,
        "plan": [{
            "agent": "quant",
            "question": "NVDA year-to-date return, window ytd.",
            "tickers": ["NVDA"],
        }],
    }
    fake = FakeModel(json.dumps(plan))
    out = coordinate(
        {
            "question": "decide for yourself",
            "history": [{
                "question": "Should I buy nvidia stock?",
                "reply": "Which ticker should I evaluate?",
                "agents": {},
            }],
        },
        model=fake,
    )
    message = fake.seen[0][1]["content"]
    assert "Should I buy nvidia stock?" in message
    assert "Earlier:" in message and "NVDA" in message
    assert out["plan"][0]["tickers"] == ["NVDA"]


def test_a_new_question_that_names_companies_drops_the_earlier_ticker():
    raw = json.dumps({
        "reply": None,
        "plan": [{
            "agent": "fundamental",
            "question": "Latest annual revenue for KO, PEP, and NVDA.",
            "tickers": ["KO", "PEP", "NVDA"],
        }],
    })
    out = coordinate(
        {
            "question": "What was Coca-Cola and PepsiCo's revenue last year?",
            "history": [{
                "question": "Should I buy NVIDIA stock?",
                "reply": None,
                "agents": {"fundamental": "NVIDIA revenue was 215 billion."},
            }],
        },
        model=FakeModel(raw),
    )
    assert out["plan"] == [{
        "agent": "fundamental",
        "question": "Latest annual revenue for KO, PEP, and NVDA.",
        "tickers": ["KO", "PEP"],
    }]


def test_an_empty_question_does_not_call_the_model():
    fake = FakeModel('{"reply": null, "plan": []}')
    out = coordinate({"question": "  "}, model=fake)
    assert out["reply"] == "Ask a finance question."
    assert fake.seen == []


def _handlers(calls):
    def make(name):
        def handler(request):
            calls.append((name, request))
            return Result(f"{name} answer", (), (), (), ())
        return handler
    return {name: make(name) for name in AGENTS}
