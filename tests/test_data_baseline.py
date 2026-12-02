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
