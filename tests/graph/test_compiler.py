"""The compiler writes the answer. The validator does not. No model calls unless a test passes one in."""

from agent.graph.compiler import _env_composer, _source_line, compile
from agent.graph.validator import validate
from tests.graph.test_validator import CITE, _result, _state


def _composer(*drafts):
    calls = []

    def compose(question, kept, sources, notes, rejected):
        calls.append({"question": question, "kept": kept, "sources": sources, "notes": notes, "rejected": rejected})
        draft = drafts[len(calls) - 1]
        if isinstance(draft, Exception):
            raise draft
        return draft

    return compose, calls


def _ready(state):
    """The validator's pass, so the compiler sees the notes it would see on the graph."""
    checked = validate(state)
    return {**state, "validation": checked["validation"]}


def test_a_clean_result_is_stitched_into_the_answer():
    out = compile(_ready(_state({"quant": _result("SPY returned 11.24% over the year to 2026-11-10.")})))
    assert out["answer"] == "SPY returned 11.24% over the year to 2026-11-10."
    assert out["citations"] == [CITE]
    assert out["answer_rows"][0]["agent"] == "quant"
    assert out["validation"]["answer"]["source"] == "stitched"
    assert out["feedback"] == []


def test_two_agents_are_labelled_in_the_stitch():
    state = _state({
        "fundamental": _result("KO revenue was stated."),
        "quant": _result("SPY returned 11.24%."),
    })
    out = compile(_ready(state))
    assert "Filings: KO revenue was stated." in out["answer"]
    assert "Market data: SPY returned 11.24%." in out["answer"]


def test_a_draft_with_an_unchecked_number_is_sent_back_to_the_compiler_only():
    compose, calls = _composer("SPY gained 11.24%, about 12% a year.", "Over the year SPY gained 11.24%.")
    out = compile(_ready(_state({"quant": _result("SPY returned 11.24%.")})), compose=compose)
    assert out["answer"] == "Over the year SPY gained 11.24%."
    assert out["validation"]["answer"]["attempts"] == 2
    assert out["feedback"] == []
    assert calls[0]["rejected"] == [] and calls[1]["rejected"] == ["12"]


def test_after_two_bad_drafts_the_stitch_is_used():
    compose, calls = _composer(*["SPY gained about 12% a year."] * 3)
    out = compile(_ready(_state({"quant": _result("SPY returned 11.24%.")})), compose=compose)
    assert out["answer"] == "SPY returned 11.24%."
    record = out["validation"]["answer"]
    assert record["source"] == "stitched" and record["attempts"] == 3 and len(record["rejected"]) == 3
    assert len(calls) == 3


def test_a_compiler_error_keeps_the_stitch():
    compose, calls = _composer(RuntimeError("no key"))
    out = compile(_ready(_state({"quant": _result("SPY returned 11.24%.")})), compose=compose)
    assert out["answer"] == "SPY returned 11.24%."
    assert out["validation"]["answer"]["error"] == "RuntimeError: no key"
    assert len(calls) == 1


def test_the_compiler_is_given_the_original_question():
    compose, calls = _composer("SPY returned 11.24%.")
    compile(_ready(_state({"quant": _result("SPY returned 11.24%.")})), compose=compose)
    assert calls[0]["question"] == "What did SPY return over the last year?"


def test_the_compiler_gets_the_citations_and_the_notes():
    compose, calls = _composer("SPY returned 11.24%.")
    gap = {"kind": "user_input", "name": "portfolio weights"}
    compile(_ready(_state({"quant": _result("SPY returned 11.24%.", gaps=[gap])})), compose=compose)
    assert calls[0]["sources"] == {"quant": [CITE]}
    assert "Needs from you: portfolio weights." in calls[0]["notes"]


def test_a_last_round_drops_the_unchecked_sentence():
    state = _state({"quant": _result("SPY returned 11.24%. Its VaR is 1.85%.")}, revisions=2)
    out = compile(_ready(state))
    assert out["answer"].startswith("SPY returned 11.24%.")
    assert "1.85" not in out["answer"]
    assert "Left out 1 statement with a number no tool returned." in out["validation"]["notes"]


def test_stitch_skips_the_model(monkeypatch):
    from agent.graph import compiler

    def boom(model=None):
        raise AssertionError("compiler model built")

    monkeypatch.setattr(compiler, "model_composer", boom)
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")
    compile(_ready(_state({"quant": _result("SPY returned 11.24%.")})))


def test_the_compiler_is_on_unless_stitch_is_set(monkeypatch):
    from agent.graph import compiler

    monkeypatch.setattr(compiler, "model_composer", lambda model=None: "composer")
    monkeypatch.delenv("VALIDATOR_COMPOSE", raising=False)
    assert _env_composer() == "composer"
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")
    assert _env_composer() is None


def test_sources_are_short_references_without_ids():
    filing = {"source": "filing", "ticker": "MSFT", "date": "2026-07-29", "id": "0001193125-26-323660",
              "form": "10-K", "label": "MSFT 10-K FY26"}
    fred = {"source": "fred", "ticker": "DGS10", "date": "2026-11-10", "id": "DGS10@2026-11-10"}
    assert _source_line(filing) == "MSFT 10-K FY26"
    assert _source_line(CITE) == "SPY price series dated 2026-11-10"
    assert _source_line(fred) == "FRED DGS10 series dated 2026-11-10"
