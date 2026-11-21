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


def test_a_clean_result_becomes_the_answer_with_its_rows_and_citations():
    out = validate(_state({"quant": _result("SPY returned 11.24% over the year to 2026-11-10.")}))
    assert out["answer"] == "SPY returned 11.24% over the year to 2026-11-10."
    assert out["citations"] == [CITE]
    assert out["answer_rows"][0]["agent"] == "quant"
    assert out["validation"]["verdict"] == "pass"
    assert out["feedback"] == []


def test_a_number_no_tool_returned_sends_the_agent_back_through_the_coordinator():
    out = validate(_state({"quant": _result("SPY returned 11.24%, and its VaR is 1.85%.")}))
    assert "answer" not in out
    assert out["revisions"] == 1
    assert out["feedback"][0].startswith("recheck quant: the numbers 1.85")
    assert ("quant", "numbers") in _failed(out)
    assert out["validation"]["verdict"] == "revise"


def test_after_the_last_round_the_unchecked_sentence_is_left_out_and_said():
    out = validate(_state({"quant": _result("SPY returned 11.24%. Its VaR is 1.85%.")}, revisions=MAX_REVISIONS))
    assert out["answer"].startswith("SPY returned 11.24%.")
    assert "1.85" not in out["answer"].split("Still missing")[0]
    assert "Left out 1 statement with a number no tool returned." in out["answer"]
    assert out["validation"]["verdict"] == "answered_with_failures"


def test_numbers_from_the_question_years_and_small_counts_are_not_flagged():
    question = "What is the 5-year VaR of a 60/40 SPY/TLT portfolio in 2026?"
    text = "For the 60/40 portfolio over 5 years in 2026, SPY returned 11.24% (3 checks)."
    out = validate(_state({"quant": _result(text)}, question=question))
    assert "answer" in out and not _failed(out)


def test_a_gap_another_agent_owns_goes_to_the_coordinator_with_its_kind_first():
    result = _result("Diluted EPS is 6.42.", rows=[{"ticker": "AAPL", "concept": "eps_diluted", "display": "6.42"}],
                     gaps=[{"kind": "price", "name": "AAPL last close for P/E"}])
    out = validate(_state({"fundamental": result}))
    assert out["feedback"] == ["price: AAPL last close for P/E (asked for by fundamental)"]


def test_a_gap_nobody_can_fill_is_said_in_the_answer_without_another_round():
    result = _result("Weights are needed.", rows=[], citations=[],
                     gaps=[{"kind": "user_input", "name": "portfolio weights"}])
    out = validate(_state({"quant": result}))
    assert "Needs from you: portfolio weights." in out["answer"]
    assert out["validation"]["verdict"] == "answered_with_notes"


def test_a_failed_agent_is_reported_and_the_others_still_answer():
    out = validate(_state({
        "macro": {"text": "The macro agent could not answer: TimeoutError", "rows": [], "passages": [],
                  "citations": [], "gaps": [{"kind": "agent_error", "name": "macro"}]},
        "quant": _result("SPY returned 11.24%."),
    }))
    assert "SPY returned 11.24%." in out["answer"]
    assert "The macro agent failed" in out["answer"]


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
    assert "Market data data warning: USO is a futures fund" in out["answer"]


def test_a_result_object_is_accepted_as_well_as_a_dict():
    result = Result("SPY returned 11.24%.", (_row(),), (), (Citation("price", "SPY", "2026-11-10", "snap"),), ())
    out = validate(_state({"quant": result}))
    assert out["answer"] == "SPY returned 11.24%."


def test_each_round_is_kept_in_the_report():
    first = validate(_state({"quant": _result("VaR is 1.85%.")}))
    second = validate(_state({"quant": _result("SPY returned 11.24%.")}, revisions=1,
                             validation=first["validation"]))
    rounds = second["validation"]["rounds"]
    assert [r["round"] for r in rounds] == [0, 1]
    assert rounds[0]["failed"] == 1 and rounds[1]["failed"] == 0


def test_a_composed_answer_is_used_only_when_every_number_is_checked():
    results = {"quant": _result("SPY returned 11.24%.")}
    good = validate(_state(results), compose=lambda q, kept, rows: "Over the year SPY gained 11.24%.")
    bad = validate(_state(results), compose=lambda q, kept, rows: "SPY gained 11.24%, about 12% a year.")
    assert good["answer"] == "Over the year SPY gained 11.24%."
    assert bad["answer"] == "SPY returned 11.24%."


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
    assert len(state["validation"]["rounds"]) == 1 + MAX_REVISIONS
    assert "Left out 1 statement" in state["answer"]
    assert "Market data could not be fully checked" in state["answer"]


def test_a_coordinator_reply_on_a_revision_round_still_gets_an_answer():
    graph, seen = _graph(["SPY returned 14.0%."], replies=[None, "The weights are still missing."])
    state = ask("What did SPY return over the last year?", as_of="2026-11-10", graph=graph)
    assert len(seen["coordinator"]) == 2
    assert "The weights are still missing." in state["answer"]


def test_a_first_round_reply_skips_the_validator():
    graph, seen = _graph(["unused"], replies=["I only answer finance questions."])
    state = ask("Give me a pasta recipe", graph=graph)
    assert state["reply"] == "I only answer finance questions."
    assert state.get("answer") is None
    assert "validation" not in state
