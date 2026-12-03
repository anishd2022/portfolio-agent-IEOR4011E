"""The validator's checks and the revision loop, with fake agents and a fake coordinator. No model calls."""

from agent.contract import Citation, Gap, Result
from agent.graph.graph import ask, build_graph
from agent.graph.state import AGENTS, MAX_REVISIONS
from agent.graph.validator import validate

CITE = {"source": "price", "ticker": "SPY", "date": "2026-11-10", "id": "quant-snapshot@2026-11-16"}


def _row(value="11.24%", end="2026-11-10", **extra):
    return {"ticker": "SPY", "metric": "total_return", "value": 0.1124, "display": value,
            "start": "2025-11-10", "end": end, **extra}


def _result(text, rows=None, citations=None, gaps=None, passages=None):
    return {
        "text": text,
        "rows": [_row()] if rows is None else rows,
        "passages": passages or [],
        "citations": [CITE] if citations is None else citations,
        "gaps": gaps or [],
    }


def _state(results, revisions=0, question="What did SPY return over the last year?", **extra):
    return {"question": question, "as_of": "2026-11-10", "results": results, "revisions": revisions,
            "plan": [{"agent": name, "question": question, "tickers": ["SPY"]} for name in results], **extra}


def _failed(out):
    return {(c["agent"], c["check"]) for c in out["validation"]["checks"] if c["status"] == "fail"}


# ---------------------------------------------------------------- single checks


def test_a_pass_returns_no_feedback_and_no_answer():
    out = validate(_state({"quant": _result("SPY returned 11.24% over the year to 2026-11-10.")}))
    assert "answer" not in out
    assert "answer_rows" not in out
    assert "citations" not in out
    assert out["feedback"] == []
    assert out["validation"]["verdict"] == "pass"


def test_a_number_no_tool_returned_sends_the_agent_back_through_the_coordinator():
    out = validate(_state({"quant": _result("SPY returned 11.24%, and its VaR is 1.85%.")}))
    assert "answer" not in out
    assert out["revisions"] == 1
    assert out["feedback"][0].startswith("recheck quant: the numbers 1.85")
    assert ("quant", "numbers") in _failed(out)
    assert out["validation"]["verdict"] == "revise"


def test_after_the_last_round_a_failure_is_a_note_and_not_another_round():
    out = validate(_state({"quant": _result("SPY returned 11.24%. Its VaR is 1.85%.")}, revisions=MAX_REVISIONS))
    assert out["feedback"] == []
    assert "answer" not in out
    assert any("Market data could not be fully checked" in note for note in out["validation"]["notes"])
    assert out["validation"]["verdict"] == "answered_with_failures"


def test_numbers_from_the_question_years_and_small_counts_are_not_flagged():
    question = "What is the 5-year VaR of a 60/40 SPY/TLT portfolio in 2026?"
    text = "For the 60/40 portfolio over 5 years in 2026, SPY returned 11.24% (3 checks)."
    out = validate(_state({"quant": _result(text)}, question=question))
    assert out["feedback"] == [] and not _failed(out)


def _eps(ticker="JPM", value=20.02, display="20.02", period="2025-12-31"):
    return _result(
        f"Diluted EPS is {display}.",
        rows=[{
            "ticker": ticker,
            "concept": "eps_diluted",
            "value": value,
            "display": display,
            "period_end": period,
            "found": True,
        }],
        citations=[{"source": "filing", "ticker": ticker, "date": "2026-02-13", "id": "filing-1"}],
        gaps=[],
    )


def test_a_price_multiple_with_eps_in_hand_is_sent_to_quant():
    def judge(question, plan, results):
        raise AssertionError("judge called")

    out = validate(
        _state({"fundamental": _eps()}, question="What is JPMorgan's P/E ratio?"),
        judge=judge,
    )
    assert out["revisions"] == 1
    assert out["validation"]["verdict"] == "revise"
    assert any(item.startswith("price:") and "20.02" in item and "P/E" in item for item in out["feedback"])


def test_the_same_handoff_covers_paraphrases_that_ask_for_the_multiple():
    for question in (
        "How expensive is JPMorgan stock relative to its earnings per share? Give the price-to-earnings ratio.",
        "Divide JPMorgan's current share price by its latest annual diluted EPS: what multiple do you get?",
        "What is JPM's market cap?",
    ):
        rows = _eps()
        if "market cap" in question:
            rows = _result(
                "Diluted shares are 2,800 million.",
                rows=[{"ticker": "JPM", "concept": "shares_diluted", "value": 2.8e9, "display": "2,800 million", "found": True}],
                citations=[{"source": "filing", "ticker": "JPM", "date": "2026-02-13", "id": "filing-1"}],
                gaps=[],
            )
        out = validate(_state({"fundamental": rows}, question=question))
        assert out["feedback"], question
        assert any(item.startswith("price:") for item in out["feedback"])


def test_a_plain_eps_or_revenue_question_is_not_a_handoff():
    eps = validate(_state(
        {"fundamental": _eps()},
        question="What was JPMorgan's diluted EPS for the latest annual period?",
    ))
    revenue = validate(_state(
        {"fundamental": _result("KO revenue was 47.", rows=[{"ticker": "KO", "concept": "revenue", "value": 47, "display": "47"}])},
        question="What was Coca-Cola's revenue last year?",
    ))
    assert eps["feedback"] == []
    assert revenue["feedback"] == []


def test_a_multiple_already_computed_is_not_sent_again():
    quant = _result(
        "The P/E is 16.89.",
        rows=[{"ticker": "JPM", "metric": "pe", "value": 16.89, "display": "16.89"}],
    )
    out = validate(_state(
        {"fundamental": _eps(), "quant": quant},
        question="What is JPMorgan's P/E ratio?",
    ))
    assert out["feedback"] == []


def test_a_price_to_book_question_does_not_invent_a_figure_the_filings_do_not_store():
    out = validate(_state(
        {"fundamental": _result(
            "Stockholders' equity is 340.",
            rows=[{"ticker": "JPM", "concept": "stockholders_equity", "value": 340, "display": "340"}],
            citations=[{"source": "filing", "ticker": "JPM", "date": "2026-02-13", "id": "filing-1"}],
        )},
        question="What is JPMorgan's P/B?",
    ))
    assert out["feedback"] == []


def test_a_gap_another_agent_owns_goes_to_the_coordinator_with_its_kind_first():
    result = _result("Diluted EPS is 6.42.", rows=[{"ticker": "AAPL", "concept": "eps_diluted", "display": "6.42"}],
                     gaps=[{"kind": "price", "name": "AAPL last close for P/E"}])
    out = validate(_state({"fundamental": result}))
    assert out["feedback"] == ["price: AAPL last close for P/E (asked for by fundamental)"]


def test_a_gap_whose_owner_already_answered_in_this_run_is_not_sent_back():
    fundamental = _result("Diluted EPS is 6.42.", rows=[{"ticker": "AAPL", "concept": "eps_diluted", "display": "6.42"}],
                          gaps=[{"kind": "price", "name": "AAPL YTD return"}])
    out = validate(_state({"fundamental": fundamental, "quant": _result("SPY returned 11.24%.")}))
    assert out["feedback"] == []
    gap_checks = [c for c in out["validation"]["checks"] if c["agent"] == "fundamental" and c["check"] == "gaps"]
    assert gap_checks[0]["status"] == "note" and "filled by quant" in gap_checks[0]["detail"]
    assert out["validation"]["notes"] == []


def test_a_gap_whose_owner_failed_is_still_sent_back():
    fundamental = _result("Diluted EPS is 6.42.", rows=[{"ticker": "AAPL", "concept": "eps_diluted", "display": "6.42"}],
                          gaps=[{"kind": "price", "name": "AAPL last close"}])
    quant = _result("", rows=[], citations=[], gaps=[{"kind": "agent_error", "name": "quant"}])
    out = validate(_state({"fundamental": fundamental, "quant": quant}))
    assert "price: AAPL last close (asked for by fundamental)" in out["feedback"]


def test_a_gap_nobody_can_fill_is_said_in_the_answer_without_another_round():
    result = _result("Weights are needed.", rows=[], citations=[],
                     gaps=[{"kind": "user_input", "name": "portfolio weights"}])
    out = validate(_state({"quant": result}))
    assert "Needs from you: portfolio weights." in out["validation"]["notes"]
    assert out["validation"]["verdict"] == "answered_with_notes"


def test_a_failed_agent_is_reported_and_the_others_still_answer():
    out = validate(_state({
        "macro": {"text": "The macro agent could not answer: TimeoutError", "rows": [], "passages": [],
                  "citations": [], "gaps": [{"kind": "agent_error", "name": "macro"}]},
        "quant": _result("SPY returned 11.24%."),
    }))
    assert out["feedback"] == []
    assert any("The macro agent failed" in note for note in out["validation"]["notes"])


def test_rows_dated_after_the_as_of_date_are_a_look_ahead_leak():
    out = validate(_state({"quant": _result("SPY returned 11.24%.", rows=[_row(end="2026-11-16")])}))
    assert ("quant", "as_of") in _failed(out)
    assert "dated after the as-of date 2026-11-10" in out["feedback"][0]


def test_rows_without_a_citation_are_sent_back():
    out = validate(_state({"quant": _result("SPY returned 11.24%.", citations=[])}))
    assert ("quant", "citations") in _failed(out)


def test_a_malformed_result_is_sent_back():
    out = validate(_state({"quant": {"text": "SPY up", "rows": "oops"}}))
    assert ("quant", "format") in _failed(out)
    assert out["feedback"][0].startswith("recheck quant: its result was malformed")


def test_a_data_warning_on_a_row_is_passed_on_to_the_user():
    row = _row(warnings=["USO is a futures fund: returns include roll yield"])
    out = validate(_state({"quant": _result("SPY returned 11.24%.", rows=[row])}))
    assert any("Market data data warning: USO is a futures fund" in note for note in out["validation"]["notes"])


def test_a_result_object_is_accepted_as_well_as_a_dict():
    result = Result("SPY returned 11.24%.", (_row(),), (), (Citation("price", "SPY", "2026-11-10", "snap"),), ())
    out = validate(_state({"quant": result}))
    assert out["feedback"] == []
    assert out["validation"]["verdict"] == "pass"


def test_rows_with_no_text_are_sent_back_because_the_answer_only_reads_text():
    out = validate(_state({"quant": _result("")}))
    assert ("quant", "empty") in _failed(out)
    assert out["feedback"] == ["recheck quant: it returned data but no answer text; answer its task again and state its findings"]


def test_each_round_is_kept_in_the_report():
    first = validate(_state({"quant": _result("VaR is 1.85%.")}))
    second = validate(_state({"quant": _result("SPY returned 11.24%.")}, revisions=1,
                             validation=first["validation"]))
    rounds = second["validation"]["rounds"]
    assert [r["round"] for r in rounds] == [0, 1]
    assert rounds[0]["failed"] == 1 and rounds[1]["failed"] == 0


def _miss(agent="fundamental", problem="MSFT was asked for and is missing."):
    def judge(question, plan, results):
        judge.calls.append({"question": question, "plan": plan, "results": results})
        return {"pass": False, "problems": [{"agent": agent, "problem": problem}]}

    judge.calls = []
    return judge


def test_a_content_miss_is_a_recheck_line():
    judge = _miss()
    out = validate(_state({"fundamental": _result("KO revenue was 47.", rows=[{"ticker": "KO", "concept": "revenue", "value": 47}])}), judge=judge)
    assert "answer" not in out
    assert out["revisions"] == 1
    assert out["feedback"] == ["recheck fundamental: MSFT was asked for and is missing."]


def test_a_content_miss_on_the_last_round_is_a_note():
    out = validate(
        _state({"fundamental": _result("KO revenue was 47.", rows=[{"ticker": "KO", "concept": "revenue", "value": 47}])},
               revisions=MAX_REVISIONS),
        judge=_miss(),
    )
    assert out["feedback"] == []
    assert "answer" not in out
    assert any("MSFT was asked for and is missing." in note for note in out["validation"]["notes"])


def test_a_code_failure_does_not_call_the_judge():
    def judge(question, plan, results):
        raise AssertionError("judge called")

    out = validate(_state({"quant": _result("SPY returned 11.24%, and its VaR is 1.85%.")}), judge=judge)
    assert out["feedback"][0].startswith("recheck quant: the numbers 1.85")


def test_the_judge_sees_the_question_and_each_raw_result():
    judge = _miss()
    text = "KO revenue was 47."
    validate(_state({"fundamental": _result(text, rows=[{"ticker": "KO", "concept": "revenue", "value": 47}])}), judge=judge)
    assert judge.calls[0]["question"] == "What did SPY return over the last year?"
    assert judge.calls[0]["results"]["fundamental"]["text"] == text


def test_judge_off_skips_the_model(monkeypatch):
    from agent.graph import validator

    def boom():
        raise AssertionError("model judge built")

    monkeypatch.setattr(validator, "model_judge", boom)
    monkeypatch.setenv("VALIDATOR_JUDGE", "off")
    out = validate(_state({"quant": _result("SPY returned 11.24%.")}))
    assert out["feedback"] == []


def test_a_coordinator_reply_on_a_revision_blocks_another_round():
    out = validate(
        _state({"quant": _result("SPY returned 11.24%.")}, revisions=1, reply="The weights are still missing."),
        judge=_miss(agent="quant", problem="The return does not answer the task."),
    )
    assert out["feedback"] == []
    assert "The weights are still missing." in out["validation"]["notes"]


# ---------------------------------------------------------------- the loop on the graph


def _graph(results_by_round, plans=None, replies=None):
    """A fake coordinator that plans quant each round; quant answers from a script."""
    seen = {"coordinator": [], "quant": []}

    def coordinate(state):
        seen["coordinator"].append(list(state.get("feedback") or []))
        n = len(seen["coordinator"]) - 1
        if replies and n < len(replies) and replies[n]:
            return {"reply": replies[n], "plan": [], "feedback": []}
        if state.get("revisions", 0) == 0:
            return {"plan": [{"agent": "quant", "question": "SPY 1y return", "tickers": ["SPY"]}],
                    "results": {"__reset__": True}, "feedback": []}
        return {"plan": [{"agent": "quant", "question": "SPY 1y return, recheck", "tickers": ["SPY"]}],
                "feedback": []}

    def quant(request):
        n = len(seen["quant"])
        seen["quant"].append(request.question)
        text = results_by_round[min(n, len(results_by_round) - 1)]
        return Result(text, (_row(),), (), (Citation("price", "SPY", "2026-11-10", "snap"),), ())

    handlers = {name: (quant if name == "quant" else (lambda r: Result("", (), (), (), ()))) for name in AGENTS}
    return build_graph(coordinate=coordinate, handlers=handlers), seen


def test_a_bad_first_answer_is_fixed_on_the_second_round():
    graph, seen = _graph(["SPY returned 14.0%.", "SPY returned 11.24%."])
    state = ask("What did SPY return over the last year?", as_of="2026-11-10", graph=graph)
    assert state["answer"] == "SPY returned 11.24%."
    assert len(seen["coordinator"]) == 2
    assert seen["coordinator"][1][0].startswith("recheck quant: the numbers 14.0")
    assert [r["failed"] for r in state["validation"]["rounds"]] == [1, 0]
    assert state["revisions"] == 0 and state["feedback"] == []  # reset for the next question


def test_the_loop_stops_after_the_last_revision():
    graph, seen = _graph(["SPY returned 14.0%."])
    state = ask("What did SPY return over the last year?", as_of="2026-11-10", graph=graph)
    assert len(seen["coordinator"]) == 1 + MAX_REVISIONS
    assert state.get("answer")
    assert len(state["validation"]["rounds"]) == 1 + MAX_REVISIONS
    notes = state["validation"]["notes"]
    assert any("Left out 1 statement" in note for note in notes)
    assert any("Market data could not be fully checked" in note for note in notes)


def test_a_coordinator_reply_on_a_revision_round_still_gets_an_answer():
    graph, seen = _graph(["SPY returned 14.0%."], replies=[None, "The weights are still missing."])
    state = ask("What did SPY return over the last year?", as_of="2026-11-10", graph=graph)
    assert len(seen["coordinator"]) == 2
    assert "The weights are still missing." in state["validation"]["notes"]


def test_a_first_round_reply_skips_the_validator():
    graph, seen = _graph(["unused"], replies=["I only answer finance questions."])
    state = ask("Give me a pasta recipe", graph=graph)
    assert state["reply"] == "I only answer finance questions."
    assert state.get("answer") is None
    assert "validation" not in state
