"""Config A2: the LLM with the question's raw data in its prompt, no tools."""

from evals import configs, oracle
from evals.context import build
from evals.dataset import load


def _items():
    return {it.id: it for it in load()}


def test_a2_config_registered():
    assert configs.CONFIGS["A2"]["system"] == "standalone_data"


def test_context_gives_raw_inputs_not_answers():
    items = _items()
    pe = build(items["B07-p1"])
    assert "EarningsPerShareDiluted" in pe and "Adjusted daily closes" in pe
    answer = oracle.pe_ratio("JPM", items["B07-p1"].as_of)["value"]
    assert f"{answer:.2f}" not in pe  # the computed P/E is never in the prompt
    cpi = build(items["B05-p1"])
    assert "CPIAUCSL" in cpi and "%" not in cpi.split("\n", 1)[1]


def test_context_covers_every_numeric_question():
    for iid, it in _items().items():
        if it.spec.get("expected_values"):
            assert "No data files" not in build(it), iid


def test_a2_has_no_trajectory():
    from evals.graders import grade_trajectory
    item = _items()["B01-p1"]
    assert grade_trajectory(item, {"system": "standalone_data", "tools": []}, True) == {"applicable": False}


def test_a2_has_data_for_every_eval150_answer_item():
    """A2 must never silently fall back to plain A on the final 150 (Dec 9: context.py extended to the bank oracles)."""
    from evals import dataset
    ids = set(open("evals/final/eval150_items.txt").read().split())
    items = [i for i in dataset.load("evals/dataset_v3_bank.yaml") if i.id in ids and i.disposition == "answer"]
    assert len(items) == 110
    assert all(not build(i).startswith("No data") for i in items)
