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
    assert "1.85" not in out["answer"]
    assert "Still missing" not in out["answer"]
    assert "Left out 1 statement with a number no tool returned." in out["validation"]["notes"]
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


def test_a_gap_whose_owner_already_answered_in_this_run_is_not_sent_back():
    fundamental = _result("Diluted EPS is 6.42.", rows=[{"ticker": "AAPL", "concept": "eps_diluted", "display": "6.42"}],
                          gaps=[{"kind": "price", "name": "AAPL YTD return"}])
    out = validate(_state({"fundamental": fundamental, "quant": _result("SPY returned 11.24%.")}))
    assert "feedback" not in out or out["feedback"] == []
    assert "answer" in out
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
    assert "SPY returned 11.24%." in out["answer"]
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
    assert out["answer"] == "SPY returned 11.24%."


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


def _composer(*drafts):
    """A fake composer that returns the drafts in order and records what it was given."""
    calls = []

    def compose(question, kept, sources, notes, rejected):
        calls.append({"question": question, "kept": kept, "sources": sources, "notes": notes, "rejected": rejected})
        draft = drafts[len(calls) - 1]
        if isinstance(draft, Exception):
            raise draft
        return draft

    return compose, calls


def test_a_composed_answer_is_used_only_when_every_number_is_checked():
    results = {"quant": _result("SPY returned 11.24%.")}
    good, _ = _composer("Over the year SPY gained 11.24%.")
    out = validate(_state(results), compose=good)
    assert out["answer"] == "Over the year SPY gained 11.24%."
    assert out["validation"]["answer"] == {"source": "composed", "attempts": 1, "rejected": [], "error": None}


def test_a_draft_with_an_unchecked_number_is_sent_back_and_the_fix_is_used():
    compose, calls = _composer("SPY gained 11.24%, about 12% a year.", "Over the year SPY gained 11.24%.")
    out = validate(_state({"quant": _result("SPY returned 11.24%.")}), compose=compose)
    assert out["answer"] == "Over the year SPY gained 11.24%."
    assert out["validation"]["answer"]["attempts"] == 2
    assert calls[0]["rejected"] == [] and calls[1]["rejected"] == ["12"]


def test_after_the_retries_the_stitched_text_is_used():
    compose, calls = _composer(*["SPY gained about 12% a year."] * 3)
    out = validate(_state({"quant": _result("SPY returned 11.24%.")}), compose=compose)
    assert out["answer"] == "SPY returned 11.24%."
    record = out["validation"]["answer"]
    assert record["source"] == "stitched" and record["attempts"] == 3 and len(record["rejected"]) == 3
    assert len(calls) == 3


def test_a_composer_error_keeps_the_stitched_text_without_a_retry():
    compose, calls = _composer(RuntimeError("no key"))
    out = validate(_state({"quant": _result("SPY returned 11.24%.")}), compose=compose)
    assert out["answer"] == "SPY returned 11.24%."
    assert out["validation"]["answer"]["error"] == "RuntimeError: no key"
    assert len(calls) == 1


def test_the_composer_gets_the_citations_and_the_notes():
    compose, calls = _composer("SPY returned 11.24%.")
    gap = {"kind": "user_input", "name": "portfolio weights"}
    validate(_state({"quant": _result("SPY returned 11.24%.", gaps=[gap])}), compose=compose)
    assert calls[0]["sources"] == {"quant": [CITE]}
    assert "Needs from you: portfolio weights." in calls[0]["notes"]


def test_sources_are_short_references_without_ids():
    from agent.graph.validator import _source_line

    filing = {"source": "filing", "ticker": "MSFT", "date": "2026-07-29", "id": "0001193125-26-323660",
              "form": "10-K", "label": "MSFT 10-K FY26"}
    fred = {"source": "fred", "ticker": "DGS10", "date": "2026-11-10", "id": "DGS10@2026-11-10"}
    assert _source_line(filing) == "MSFT 10-K FY26"
    assert _source_line(CITE) == "SPY price series dated 2026-11-10"
    assert _source_line(fred) == "FRED DGS10 series dated 2026-11-10"


def test_the_composer_is_on_unless_stitch_is_set(monkeypatch):
    from agent.graph import validator

    monkeypatch.setattr(validator, "model_composer", lambda: "composer")
    monkeypatch.delenv("VALIDATOR_COMPOSE", raising=False)
    assert validator._env_composer() == "composer"
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")
    assert validator._env_composer() is None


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
