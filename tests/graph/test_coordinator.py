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


def test_rate_shock_runs_macro_and_quant_in_the_existing_langgraph_pipeline():
    calls = []
    plan = {
        "reply": None,
        "plan": [
            {"agent": "macro", "question": "Get dated DGS10 yield context around the requested shock.", "tickers": []},
            {"agent": "quant", "question": "Estimate KO weekly sensitivity to a +100 bp DGS10 shock using rate_sensitivity; report model limits.", "tickers": ["KO"]},
        ],
    }
    fake = FakeModel(json.dumps(plan))
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
    )

    state = ask("How much will KO fall if Treasury yields rise 100 basis points?", as_of="2026-11-10", graph=graph)

    assert {name for name, _ in calls} == {"macro", "quant"}
    requests = {name: request for name, request in calls}
    assert requests["macro"].tickers == ()
    assert requests["quant"].tickers == ("KO",)
    assert "100 bp" in requests["quant"].question
    assert all(request.as_of == "2026-11-10" for _, request in calls)
    assert set(state["results"]) == {"macro", "quant"}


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
    plan = {
        "reply": None,
        "plan": [{
            "agent": "quant",
            "question": "AAPL diluted EPS for the latest annual period is 6.42. Compute the P/E from that figure and the latest price. Do not look up the EPS.",
            "tickers": ["AAPL"],
        }],
    }
    fake = FakeModel(json.dumps(plan))
    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=fake),
        handlers=_handlers(calls),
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
    assert "6.42" in fake.seen[0][1]["content"]
    assert [name for name, _ in calls] == ["quant"]
    assert calls[0][1].tickers == ("AAPL",)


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


def test_a_price_multiple_is_planned_before_anyone_runs_and_quant_is_not_in_the_first_step():
    raw = json.dumps({
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "JPM diluted EPS for the latest annual period", "tickers": ["JPM"]},
            {"agent": "macro", "question": "Latest 10-year Treasury yield, as a level.", "tickers": []},
            {"agent": "quant", "question": "Compute the P/E now.", "tickers": ["JPM"]},
        ],
    })
    out = coordinate(
        {"question": "What is JPMorgan's P/E, and what is the 10-year yield?"},
        model=FakeModel(raw),
    )
    assert [task["agent"] for task in out["plan"]] == ["fundamental", "macro"]
    assert out["flow"][0]["needs"][0]["concept"] == "eps_diluted"
    assert out["flow"][0]["tickers"] == ["JPM"]


def test_a_revenue_question_does_not_grow_a_later_step():
    raw = json.dumps({
        "reply": None,
        "plan": [{
            "agent": "fundamental",
            "question": "KO revenue for the latest annual period",
            "tickers": ["KO"],
        }],
    })
    out = coordinate({"question": "What was Coca-Cola's revenue last year?"}, model=FakeModel(raw))
    assert out["flow"] == []
    assert [task["agent"] for task in out["plan"]] == ["fundamental"]


def test_the_planned_second_step_runs_quant_with_the_figure_and_does_not_call_the_model_again():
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
        json.dumps({"reply": "The model should not be asked again.", "plan": []}),
    ]

    class Scripted:
        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools):
            self.calls += 1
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
    assert model.calls == 1
    assert len(plans) == 1
    assert [name for name, _ in calls] == ["fundamental", "quant"]
    assert "20.02" in calls[1][1].question
    assert calls[1][1].tickers == ("JPM",)
    assert len(state["validation"]["rounds"]) == 1
    assert "16.89" in state["answer"]
    assert "20.02" in state["answer"]


def test_other_quant_work_stays_in_the_first_round_when_a_multiple_waits():
    raw = json.dumps({
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "KO diluted EPS for the latest annual period", "tickers": ["KO"]},
            {"agent": "macro", "question": "Latest 10-year Treasury yield, as a level.", "tickers": []},
            {
                "agent": "quant",
                "question": "Estimate KO's weekly return sensitivity to a 100bp rise in the 10-year.",
                "tickers": ["KO"],
            },
        ],
    })
    out = coordinate(
        {"question": "What is KO's P/E, and how much would KO's weekly return move if the 10-year yield rises 100 basis points?"},
        model=FakeModel(raw),
    )
    assert [task["agent"] for task in out["plan"]] == ["fundamental", "macro", "quant"]
    assert "sensitivity" in out["plan"][2]["question"]
    assert "P/E" not in out["plan"][2]["question"]
    assert out["flow"][0]["needs"][0]["concept"] == "eps_diluted"
    assert out["flow"][0]["tickers"] == ["KO"]
    assert "also" not in out["flow"][0]


def test_a_missing_quant_task_is_restored_from_the_question():
    raw = json.dumps({
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "KO diluted EPS for the latest annual period", "tickers": ["KO"]},
            {"agent": "macro", "question": "Latest 10-year Treasury yield, as a level.", "tickers": []},
        ],
    })
    out = coordinate(
        {"question": "What is KO's P/E, and how much would KO's weekly return move if the 10-year yield rises 100 basis points?"},
        model=FakeModel(raw),
    )
    quant = next(task for task in out["plan"] if task["agent"] == "quant")
    assert "weekly return" in quant["question"]
    assert "P/E" not in quant["question"]
    assert quant["tickers"] == ["KO"]
    assert out["flow"][0]["needs"][0]["concept"] == "eps_diluted"


def test_a_clause_the_plan_skipped_is_routed_on_its_own():
    plans = [
        json.dumps({
            "reply": None,
            "plan": [
                {"agent": "fundamental", "question": "NVDA diluted shares outstanding for the latest annual period", "tickers": ["NVDA"]},
                {"agent": "quant", "question": "70/30 NVDA/GLD weekly return sensitivity to a 100 basis point rise in the 10-year.", "tickers": ["NVDA", "GLD"]},
            ],
        }),
        json.dumps({
            "reply": None,
            "plan": [
                {"agent": "macro", "question": "Is the unemployment rate rising or falling?", "tickers": []},
            ],
        }),
    ]

    class Scripted:
        def __init__(self):
            self.calls = 0
            self.seen = []

        def complete(self, messages, tools):
            self.calls += 1
            self.seen.append(messages[1]["content"])
            return ModelTurn(text=plans.pop(0))

    model = Scripted()
    out = coordinate(
        {"question": "I have 70% NVDA and 30% gold. What's NVDA's market cap, what happens to that book if the 10-year jumps 100 basis points, and is unemployment rising or falling?"},
        model=model,
    )
    assert model.calls == 2
    assert "unemployment" in model.seen[1]
    assert "market cap" not in model.seen[1].lower()
    macro = next(task for task in out["plan"] if task["agent"] == "macro")
    assert "unemployment" in macro["question"]
    assert [task["agent"] for task in out["plan"]] == ["fundamental", "quant", "macro"]
    assert out["flow"][0]["needs"][0]["spoken"] == "market cap"


def test_a_multiple_and_unemployment_does_not_invent_a_quant_task():
    raw = json.dumps({
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "JPM diluted EPS for the latest annual period", "tickers": ["JPM"]},
            {"agent": "macro", "question": "Latest unemployment rate.", "tickers": []},
        ],
    })
    out = coordinate(
        {"question": "What is JPM's P/E and the latest unemployment rate?"},
        model=FakeModel(raw),
    )
    assert [task["agent"] for task in out["plan"]] == ["fundamental", "macro"]


def test_a_risk_comparison_does_not_join_the_multiple_or_its_tickers():
    raw = json.dumps({
        "reply": None,
        "plan": [
            {"agent": "fundamental", "question": "KO diluted EPS for the latest annual period", "tickers": ["KO"]},
            {
                "agent": "quant",
                "question": "Compare the volatility of KO versus MSFT. Do not compute the P/E yet.",
                "tickers": ["KO", "MSFT"],
            },
        ],
    })
    out = coordinate(
        {"question": "What is KO's P/E and how risky is KO versus MSFT?"},
        model=FakeModel(raw),
    )
    quant = next(task for task in out["plan"] if task["agent"] == "quant")
    fundamental = next(task for task in out["plan"] if task["agent"] == "fundamental")
    assert quant["tickers"] == ["KO", "MSFT"]
    assert "volatility" in quant["question"]
    assert "P/E" not in quant["question"]
    assert fundamental["tickers"] == ["KO"]
    assert out["flow"][0]["tickers"] == ["KO"]


def test_a_later_quant_call_keeps_the_result_it_already_had():
    calls = []
    plan = {
        "reply": None,
        "plan": [{
            "agent": "quant",
            "question": "Estimate KO's weekly return sensitivity to a 100bp rise in the 10-year.",
            "tickers": ["KO"],
        }],
    }

    def quant(request):
        calls.append(request)
        return Result(
            "The weekly return impact is 0.45%.",
            ({"ticker": "KO", "metric": "estimated_weekly_return_impact", "value": 0.0045, "display": "0.45%"},),
            (),
            (Citation("price", "KO", "2026-11-10", "prices"),),
            (),
        )

    graph = build_graph(
        coordinate=lambda state: coordinate(state, model=FakeModel(json.dumps(plan))),
        handlers={**_handlers(calls), "quant": quant},
    )
    state = graph.invoke({
        "question": "What is KO's P/E, and how much would the weekly return move if the 10-year rises 100bp?",
        "revisions": 1,
        "feedback": ["recheck quant: the yield sensitivity is missing"],
        "results": {
            "quant": {
                "text": "The P/E is 31.88.",
                "rows": [{"ticker": "KO", "metric": "pe", "value": 31.88, "display": "31.88"}],
                "passages": [],
                "citations": [{"source": "price", "ticker": "KO", "date": "2026-11-10", "id": "prices"}],
                "gaps": [],
            }
        },
    })
    quant_result = state["results"]["quant"]
    assert "31.88" in quant_result["text"]
    assert "0.45%" in quant_result["text"]
    assert {row["metric"] for row in quant_result["rows"]} == {"pe", "estimated_weekly_return_impact"}


def test_a_multiple_and_an_independent_quant_task_both_survive_one_pass():
    calls = []
    plans = [
        json.dumps({
            "reply": None,
            "plan": [
                {"agent": "fundamental", "question": "KO diluted EPS for the latest annual period", "tickers": ["KO"]},
                {
                    "agent": "quant",
                    "question": "Estimate KO's weekly return sensitivity to a 100bp rise in the 10-year.",
                    "tickers": ["KO"],
                },
            ],
        }),
        json.dumps({"reply": "The model should not be asked again.", "plan": []}),
    ]

    class Scripted:
        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools):
            self.calls += 1
            return ModelTurn(text=plans.pop(0))

    def fundamental(request):
        calls.append(("fundamental", request))
        return Result(
            "Diluted EPS is 3.04.",
            ({"ticker": "KO", "concept": "eps_diluted", "value": 3.04, "display": "3.04",
              "period_end": "2025-12-31", "found": True},),
            (),
            (Citation("filing", "KO", "2026-02-20", "ko-10k"),),
            (),
        )

    def quant(request):
        calls.append(("quant", request.question))
        if "diluted EPS" in request.question:
            return Result(
                "The P/E is 31.88.",
                ({"ticker": "KO", "metric": "pe", "value": 31.88, "display": "31.88"},),
                (),
                (Citation("price", "KO", "2026-11-10", "prices"),),
                (),
            )
        return Result(
            "The weekly return impact is 0.45%.",
            ({"ticker": "KO", "metric": "estimated_weekly_return_impact", "value": 0.0045, "display": "0.45%"},),
            (),
            (Citation("price", "KO", "2026-11-06", "prices"),),
            (),
        )

    model = Scripted()
    handlers = _handlers(calls)
    handlers["fundamental"] = fundamental
    handlers["quant"] = quant
    graph = build_graph(coordinate=lambda state: coordinate(state, model=model), handlers=handlers)
    state = graph.invoke({
        "question": "What is KO's P/E, and how much would KO's weekly return move if the 10-year yield rises 100 basis points?",
        "revisions": 0,
    })
    quant_calls = [question for name, question in calls if name == "quant"]
    assert model.calls == 1
    assert len(quant_calls) == 2
    assert "sensitivity" in quant_calls[0]
    assert "3.04" in quant_calls[1]
    assert "sensitivity" not in quant_calls[1]
    quant_result = state["results"]["quant"]
    assert "31.88" in quant_result["text"]
    assert "0.45%" in quant_result["text"]
    assert {row["metric"] for row in quant_result["rows"]} == {"pe", "estimated_weekly_return_impact"}
    shown = " ".join(task["question"] for task in state["tasks"])
    assert "diluted EPS" in shown
    assert "3.04" in shown
    assert "sensitivity" in shown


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
