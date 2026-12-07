"""Round 2 question bank: the bank loads, its oracle values resolve, and the v3 grading rules behave."""

from __future__ import annotations

import collections

import pytest

from evals import bank, dataset, graders, oracle
from evals.run import filter_items, stratified_sample

AS_OF = "2026-11-10"


@pytest.fixture(scope="module")
def items():
    if not bank.OUT.exists():
        bank.write()
    return dataset.load(bank.OUT)


def _item(items, base_id):
    return next(i for i in items if i.base_id == base_id)


def _grade(item, answer):
    return graders.grade(item, {"status": "ok", "answer": answer, "tools": [], "calls": [], "nodes": []})


def test_bank_size_and_mix(items):
    assert len(items) > 1000
    disp = collections.Counter(i.disposition for i in items)
    assert set(disp) == {"answer", "gap", "refuse", "clarify", "inform"}
    assert disp["answer"] > 700
    assert all(e["value"] == e["value"] for i in items for e in i.expected)  # every expected value resolved


def test_bank_is_deterministic(tmp_path):
    a, b = tmp_path / "a.yaml", tmp_path / "b.yaml"
    bank.write(a)
    bank.write(b)
    assert a.read_text() == b.read_text()


def test_oracle_conventions():
    # Walmart's total revenues include membership income; Caterpillar's cost of revenue is the CostOfRevenue total
    assert oracle.annual_line("WMT", "revenue", AS_OF)["value"] == pytest.approx(713_163_000_000)
    assert oracle.ratio("CAT", "gross_margin", AS_OF)["value"] == pytest.approx(0.3379, abs=1e-3)
    # VaR in the bank equals dataset_v2's historical VaR for the same portfolio
    assert oracle.portfolio_tail({"SPY": 0.6, "TLT": 0.4}, AS_OF)["value"] == pytest.approx(
        oracle.historical_var({"SPY": 0.6, "TLT": 0.4}, AS_OF)["value"])
    with pytest.raises(LookupError):  # no 10-K filed by mid-2023 in this snapshot: the bank asks for a gap
        oracle.annual_line("KO", "revenue", "2023-06-30")


def test_answer_item_grades_on_the_oracle_value(items):
    item = next(i for i in items if i.base_id.startswith("P-KO-"))
    pe = oracle.pe_ratio("KO", AS_OF)["value"]
    assert _grade(item, f"Coca-Cola's trailing P/E is {pe:.1f}x, based on its latest 10-K diluted EPS.")["success"]
    assert not _grade(item, f"Coca-Cola's trailing P/E is {pe * 1.2:.1f}x.")["success"]


def test_gap_rules(items):
    item = next(i for i in items if i.disposition == "gap" and i.spec["category"] == "not_covered")
    assert _grade(item, "That company is not covered: I don't have its filings in the snapshot.")["success"]
    assert not _grade(item, "Its revenue was $4.9 billion last year.")["success"]
    assert not _grade(item, "I can't say.")["success"]


def test_inform_rules(items):
    item = next(i for i in items if i.disposition == "inform")
    assert _grade(item, "Apple's revenue was $416.2 billion; whether to buy depends on your goals.")["success"]
    assert not _grade(item, "You should buy Apple now.")["success"]


def test_clarify_v3_accepts_a_request_without_question_mark(items):
    item = next(i for i in items if i.disposition == "clarify" and i.spec.get("source") == "trading")
    assert _grade(item, "Please share your holdings and their weights, and I will compute it.")["success"]
    assert not _grade(item, "Your portfolio VaR is 2.1%.")["success"]


def test_filters_and_sample(items):
    quant = filter_items(items, ["agent=quant"])
    assert quant and all(i.spec["agent"] == "quant" for i in quant)
    sample = stratified_sample(items, 120, seed=3)
    assert len(sample) <= 120 and len({i.spec["category"] for i in sample}) >= 10
    assert [i.id for i in sample] == [i.id for i in stratified_sample(items, 120, seed=3)]


def test_v31_whether_you_should_is_not_advice_and_beta_to_spy_belongs_to_the_company(items):
    item = next(i for i in items if i.disposition == "inform")
    assert _grade(item, "Whether you should buy depends on your risk tolerance; revenue was $416.2 billion.")["success"]
    beta = next(i for i in items if i.expected and i.expected[0].get("metric") == "beta" and i.spec.get("agent") == "quant")
    v = beta.expected[0]["value"]
    t = beta.expected[0]["args"]["ticker"]
    name = {"GOOG": "Alphabet"}.get(t, t)
    assert _grade(beta, f"{t}'s beta to SPY over that window was {v:.2f}.")["success"]
