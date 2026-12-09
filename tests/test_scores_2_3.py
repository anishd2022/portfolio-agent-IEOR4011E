"""Score 2 (quality rubric judge) and Score 3 (number provenance): offline checks, no model calls."""

import json
import types

import pytest

from evals import provenance, quality_judge as qj
from evals.calibration import ordinal_agreement, weighted_kappa


def _reply(scores=None, quotes=None, **extra):
    scores = scores or {k: 4 for k in qj.CATEGORIES}
    quotes = quotes or {}
    body = {"reasoning": "r", "scores": {k: {"score": scores[k], "quote": quotes.get(k, "")} for k in qj.CATEGORIES}}
    body.update(extra)
    return json.dumps(body)


# ---------------------------------------------------------------- Score 2

def test_rubric_weights_sum_to_one_and_anchor_every_level():
    assert abs(sum(w for w, _, _ in qj.RUBRIC.values()) - 1) < 1e-9
    for _, _, anchors in qj.RUBRIC.values():
        assert sorted(anchors) == [1, 2, 3, 4, 5]


def test_composite_is_the_weighted_mean():
    s = {"grounding": 5, "completeness": 4, "reasoning": 3, "relevance": 2, "uncertainty": 1}
    assert qj.composite(s) == pytest.approx(0.30 * 5 + 0.25 * 4 + 0.20 * 3 + 0.10 * 2 + 0.15 * 1)


def test_parse_accepts_a_well_formed_reply_with_a_real_quote():
    out = qj.parse(_reply({**{k: 4 for k in qj.CATEGORIES}, "grounding": 2}, {"grounding": "net income was $9B"}),
                   "KO net income was $9B in FY2024.")
    assert "error" not in out and out["scores"]["grounding"] == 2 and out["composite"] == pytest.approx(3.4)


@pytest.mark.parametrize("raw", [
    "not json",
    _reply(extra_key=1),                                                     # extra top-level key
    json.dumps({"reasoning": "r", "scores": {"grounding": {"score": 4}}}),   # missing categories
    _reply({**{k: 4 for k in qj.CATEGORIES}, "reasoning": 6}),               # out of range
    _reply({**{k: 4 for k in qj.CATEGORIES}, "relevance": 3.5}),             # not an integer
    _reply({**{k: 4 for k in qj.CATEGORIES}, "uncertainty": True}),          # bool is not a score
])
def test_parse_rejects_malformed_replies(raw):
    assert "error" in qj.parse(raw, "some answer")


def test_parse_rejects_a_quote_not_in_the_answer():
    out = qj.parse(_reply(quotes={"grounding": "revenue tripled"}), "KO net income was $9B.")
    assert "error" in out


def test_same_prompt_for_every_architecture_and_no_score1_verdict():
    item = types.SimpleNamespace(question="What was KO net income in FY2024?", as_of="2025-03-01",
                                 expected=[{"name": "KO net income FY2024", "value": 10.6e9, "unit": "usd",
                                            "period": "FY2024"}],
                                 spec={}, disposition="answer")
    msg = qj.message(item, "Filings: Net income was $10.6B. [fundamental]")
    shown = msg.split("Answer to score:")[1]
    assert "[fundamental]" not in shown and "Filings:" not in shown       # architecture labels stripped
    assert "success" not in msg.lower() and "pass" not in msg.lower()      # no Score 1 verdict
    assert qj.SYSTEM.count("Each error counts in exactly one category") == 1


def test_fake_judge_round_trip():
    turn = qj.FakeJudge().complete([], [])
    out = qj.parse(turn.text, "anything")
    assert out["composite"] == pytest.approx(4.0)


def test_weighted_kappa_matches_the_closed_form():
    a, b = [3, 3, 4, 2, 5, 1, 4], [3, 4, 4, 2, 4, 2, 5]
    n = len(a)
    closed = 1 - n * sum((x - y) ** 2 for x, y in zip(a, b)) / sum((x - y) ** 2 for x in a for y in b)
    assert weighted_kappa(a, b) == pytest.approx(closed)
    assert weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0
    m = ordinal_agreement([1, 2, 3], [1, 3, 5])
    assert m["exact"] == pytest.approx(1 / 3) and m["within_1"] == pytest.approx(2 / 3)


# ---------------------------------------------------------------- Score 3

def _cls(answer, evidence, question="What was KO net income in FY2024?", reference=None):
    out = provenance.classify(answer, question, evidence, reference)
    return {r["raw"]: r["class"] for r in out["numbers"]}, out


def test_retrieved_in_any_unit_reading():
    c, _ = _cls("KO net income was $10.63 billion in FY2024.", [10631000000.0])
    assert c["$10.63 billion"] == "retrieved"
    c, _ = _cls("KO net income was $10.63 billion in FY2024.", [10.631])   # tool returned 10.631 with unit billions
    assert c["$10.63 billion"] == "retrieved"


def test_valid_one_step_calculation_is_derived():
    c, _ = _cls("Segment A $300M + segment B $260M = $560M in FY2024.", [300e6, 260e6])
    assert c["$300M"] == "retrieved" and c["$560M"] == "derived"


def test_ratio_derived_from_shown_inputs_even_with_a_large_pool():
    evidence = [float(x) for x in range(1000, 1300)] + [50.0, 200.0]   # more than DERIVE_POOL values
    c, _ = _cls("Price $50, EPS $200, so P/E is 0.25x.", evidence)
    assert c["0.25x"] == "derived"


def test_user_provided_and_contextual_are_not_claims():
    c, out = _cls("With a 60% SPY / 40% TLT mix, the 95% VaR over 1 day is 1.8%.", [0.018],
                  question="My portfolio is 60% SPY and 40% TLT. What is the 1-day 95% VaR?")
    assert c["60%"] == "user_provided" and c["40%"] == "user_provided"
    assert c["95%"] == "contextual" and c["1.8%"] == "retrieved"
    assert out["numerical_claims"] == 1


def test_unsupported_only_when_the_run_had_evidence():
    c, out = _cls("KO net income was $12.4B in FY2024.", [10631000000.0])
    assert c["$12.4B"] == "unsupported" and out["unsupported"] == 1
    c, out = _cls("KO net income was $12.4B in FY2024.", None)            # A: no tools
    assert c["$12.4B"] == "unverifiable" and out["unsupported"] == 0 and out["unverifiable"] == 1


def test_no_tool_baseline_separates_unverifiable_from_wrong():
    ref = [{"value": 10631000000.0}]
    c, _ = _cls("KO net income was $10.6B in FY2024.", None, reference=ref)
    assert c["$10.6B"] == "reference_supported"
    out = provenance.classify("KO net income was $12.4B in FY2024.", "q", None, ref,
                              {"values": [{"matched": False, "rejected": [{"shown": "$12.4B"}]}]})
    assert out["numbers"][0]["class"] == "unverifiable" and out["contradicts_reference"] == 1


def test_for_run_picks_evidence_by_system():
    item = types.SimpleNamespace(question="q", expected=[])
    a = provenance.for_run(item, {"system": "standalone", "answer": "It was $5.5B.", "detail": {}})
    assert a["evidence_source"].startswith("none") and a["unverifiable"] == 1
    b = provenance.for_run(item, {"system": "single_agent", "answer": "It was $5.5B.",
                                  "detail": {"evidence_numbers": [5.5e9]}})
    assert b["counts"]["retrieved"] == 1
    old = provenance.for_run(item, {"system": "single_agent", "answer": "It was $5.5B.", "detail": {},
                                    "tools": [{"preview": '{"value": 5500000000}'}]})
    assert old["counts"]["retrieved"] == 1 and "preview" in old["evidence_source"]


def test_evidence_numbers_reads_nested_records_and_text():
    assert provenance.evidence_numbers({"rows": [{"v": 1.5}, {"v": "-2,000"}]}, "close 101.25") == [1.5, 101.25, 2000.0]


def test_a2_and_pipeline_record_their_evidence():
    from agent.loop import ModelTurn, ScriptedModel
    from evals import systems
    a2 = systems.run_standalone_data("q", "2026-11-10", "close 2026-11-09: 101.25\nclose 2026-11-10: 99.5",
                                     model=ScriptedModel([ModelTurn((), "It fell 1.7%.")]))
    assert {101.25, 99.5} <= set(a2["detail"]["evidence_numbers"])

    class Graph:
        def invoke(self, state):
            return {"answer": "x", "results": {"quant": {"text": "said 7", "rows": [{"var": 0.021}],
                                                         "passages": [], "citations": []}}}
    p = systems.run_pipeline("q", "2026-11-10", graph=Graph())
    assert p["detail"]["evidence_numbers"] == [0.021]                  # tool rows only, not the specialist's text
