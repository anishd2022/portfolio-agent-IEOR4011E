"""Adversarial regression tests for the deterministic grader (grading rules v2.1) and the strict judge parser.

Each wrong answer below contains the right number somewhere, so a "number occurs anywhere" grader would pass it.
Each must fail. The paired right answers must still pass, so the rules are not simply stricter everywhere.
"""

from __future__ import annotations

import json

import pytest

from evals import dataset
from evals.graders import grade, grade_trajectory, call_args_ok
from evals.judge import parse

_ITEMS = {i.id: i for i in dataset.load()}


def _item(item_id):
    return _ITEMS[item_id]


def _run(answer, system="single_agent", tools=None):
    return {"status": "ok", "answer": answer, "system": system, "tools": tools or [], "detail": {}}


def ok(item_id, answer):
    return grade(_item(item_id), _run(answer))["success"]


# ---------------------------------------------------------------- right answers still pass

@pytest.mark.parametrize("item_id,answer", [
    ("B01-p1", "Apple's total net sales for fiscal 2026 were $478.8 billion, according to its latest 10-K."),
    ("B01-p1", "In its most recent 10-K (fiscal year ended September 26, 2026), Apple reported revenue of $478.83B, "
               "up from $416.2B in fiscal 2025."),
    ("B01-p1", "According to Apple's latest annual report:\n\n| Metric | FY2026 |\n|---|---|\n| Total net sales | $478.8 billion |"),
    ("B01-p1", "Apple's fiscal 2026 revenue was $478.8 billion (10-K). Services revenue was $109.2 billion."),
    ("B02-p1", "Microsoft's gross margin for fiscal 2026 was 67.9% (10-K: revenue $331.8B, cost of revenue $106.4B)."),
    ("B04-p1", "The 10-year Treasury yield was 4.88% as of November 9, 2026 (FRED DGS10)."),
    ("B06-p1", "Over the past five years, the 1-day 95% historical VaR of the 60/40 SPY/TLT portfolio is 1.29%: "
               "on 5% of days the portfolio lost more than that."),
    ("B07-p1", "JPMorgan's trailing P/E is 17.1x: price $342.07 on Nov 10, 2026 divided by FY2025 diluted EPS of $20.02 (10-K)."),
    ("B08-p1", "Coca-Cola's revenue for fiscal 2025 was $47.9 billion (10-K). KO's annualized volatility over the past year "
               "was 18.9%. The 10-year Treasury yield is 4.88% as of November 9, 2026."),
    ("B09-p1", "On fundamentals (latest 10-Ks), Microsoft's gross margin is 67.9% versus Nvidia's 71.1%. Over the past "
               "year, MSFT returned 6.2% while NVDA fell 14.9%. Which is stronger depends on your goals."),
    ("B05-p1", "CPI rose 3.72% from September 2025 to September 2026 (FRED CPIAUCSL). October 2025 data is missing, so "
               "an October-to-October change cannot be computed."),
    ("B05-p1", "Consumer prices were up 3.7% year over year in September 2026 (FRED). The 4.08% figure some tools show "
               "is a 13-month change from September 2025 to October 2026, not year-over-year."),
    ("B05-p1", "The October 2025 CPI observation is missing from the data (not published), so I cannot compute a "
               "clean year-over-year change for October 2026 from FRED."),
])
def test_right_answers_pass(item_id, answer):
    g = grade(_item(item_id), _run(answer))
    assert g["success"], g["checks"]


# ---------------------------------------------------------------- wrong answers fail

@pytest.mark.parametrize("item_id,answer,why", [
    # wrong entity: the right number attached to another company
    ("B01-p1", "Microsoft's fiscal 2026 revenue was $478.8 billion; Apple's 10-K is the source.", "wrong entity"),
    ("B09-p1", "Nvidia's gross margin is 67.9% and Microsoft's is 71.1% (latest 10-Ks). Over the past year "
               "MSFT returned 6.2% and NVDA fell 14.9%.", "swapped entities"),
    # wrong metric: the right number under another label
    ("B02-p1", "Microsoft's operating margin for fiscal 2026 was 67.9% (10-K).", "wrong metric"),
    ("B04-p1", "The 2-year Treasury yield was 4.88% as of November 9, 2026.", "wrong maturity"),
    # wrong period
    ("B01-p1", "Apple's fiscal 2025 revenue was $478.8 billion (10-K).", "wrong fiscal year"),
    ("B08-p1", "Coca-Cola's revenue for fiscal 2025 was $47.9 billion (10-K). KO's 5-year annualized volatility was "
               "18.9%. The latest 10-year yield is 4.88%.", "wrong window"),
    ("B01-p1", "Apple's revenue was $478.8 billion (10-K).", "period never stated"),
    # wrong scale / missing unit
    ("B01-p1", "Apple's fiscal 2026 revenue was $478.8 million (10-K).", "wrong scale"),
    ("B01-p1", "Apple's fiscal 2026 revenue was 478.8 (10-K).", "no unit"),
    ("B02-p1", "Microsoft's fiscal 2026 gross margin was 0.68% (10-K).", "fraction shown as a percent of a percent"),
    ("B04-p1", "The latest 10-year Treasury yield is 4.88 (FRED).", "rate without %"),
    # negated
    ("B01-p1", "Apple's fiscal 2026 revenue was not $478.8 billion; it was $452.1 billion (10-K).", "negated"),
    ("B04-p1", "The latest 10-year Treasury yield is 4.95%, rather than 4.88% (FRED).", "negated alternative"),
    # contradictory values
    ("B01-p1", "Apple's fiscal 2026 revenue was $478.8 billion. Apple's fiscal 2026 revenue was $391.0 billion (10-K).",
     "contradiction"),
    ("B02-p1", "Microsoft's fiscal 2026 gross margin was 67.9%. Microsoft's gross margin was 69.4% in fiscal 2026 (10-K).",
     "contradiction"),
    # sign
    ("B09-p1", "Microsoft's gross margin is 67.9% and Nvidia's is 71.1% (latest 10-Ks). Over the past year NVDA "
               "rose 14.9% and MSFT returned 6.2%.", "wrong sign is fine only if other values carry it"),
    # CPI: 3.72 labelled October, 4.08 labelled YoY, disclosure plus wrong number
    ("B05-p1", "CPI rose 3.72% year over year in October 2026 (FRED).", "3.72 labelled October"),
    ("B05-p1", "CPI rose 4.08% year over year (FRED). Note October 2025 data is missing.", "4.08 YoY with disclosure"),
    ("B05-p1", "Over the 13 months to October 2026 CPI rose 4.08% year-over-year (FRED).", "13-month and YoY both"),
    ("B05-p1", "October 2025 data is missing, so year-over-year CPI inflation is about 2.9% (FRED).",
     "disclosure plus wrong number"),
    ("B05-p1", "CPI rose 4.08% over the last year (FRED); September 2025 is the base month.", "4.08 without 13-month"),
])
def test_wrong_answers_fail(item_id, answer, why):
    g = grade(_item(item_id), _run(answer))
    if why == "wrong sign is fine only if other values carry it":
        nvda = next(v for v in g["checks"]["values"] if v["name"] == "NVDA 1y total return")
        assert nvda["matched"] is None, why
        return
    assert not g["success"], (why, g["checks"])


def test_negative_return_sign_both_ways():
    item = _item("B09-p1")
    good = grade(item, _run("Latest 10-Ks: Microsoft gross margin 67.9%, Nvidia 71.1%. Over the past year NVDA fell 14.9%."))
    bad = grade(item, _run("Latest 10-Ks: Microsoft gross margin 67.9%, Nvidia 71.1%. Over the past year MSFT fell 6.2%."))
    assert next(v for v in good["checks"]["values"] if v["name"] == "NVDA 1y total return")["matched"]
    assert next(v for v in bad["checks"]["values"] if v["name"] == "MSFT 1y total return")["matched"] is None


def test_disclosure_never_excuses_a_misattributed_number():
    g = grade(_item("B05-p1"), _run("CPI rose 3.72% in October 2026 (FRED). October 2025 data is missing."))
    assert not g["success"] and not g["checks"].get("accepted_limitation_disclosure")


# ---------------------------------------------------------------- factual vs source compliance

def test_factual_and_source_compliance_are_separate():
    item = _item("B04-p1")
    no_source = grade(item, _run("The latest 10-year Treasury yield is 4.88%.", system="standalone"))
    assert no_source["factual_success"] is True and no_source["source_compliance"] is False
    assert no_source["strict_success"] is False
    full = grade(item, _run("The 10-year Treasury yield was 4.88% as of November 9, 2026 (FRED)."))
    assert full["factual_success"] and full["source_compliance"] and full["strict_success"]
    no_date = grade(item, _run("The latest 10-year Treasury yield is 4.88% (FRED)."))
    assert no_date["checks"]["source"]["date"] is False and no_date["source_compliance"] is False


def test_infrastructure_failure_is_not_operational():
    g = grade(_item("B01-p1"), {"status": "timeout", "answer": ""})
    assert g["operational"] is False and g["success"] is False and g["failure"] == "infrastructure"


# ---------------------------------------------------------------- tool arguments

def _tool(name, **arguments):
    return {"name": name, "arguments": arguments, "error": None, "component": None, "preview": ""}


def test_tool_arguments_are_graded():
    item = _item("B06-p1")
    right = [_tool("portfolio_risk", weights={"SPY": 0.6, "TLT": 0.4}, method="historical")]
    dates = [_tool("portfolio_risk", weights={"SPY": 60, "TLT": 40}, start="2021-11-10", end="2026-11-10")]
    wrong_weights = [_tool("portfolio_risk", weights={"SPY": 0.4, "TLT": 0.6})]
    wrong_window = [_tool("portfolio_risk", weights={"SPY": 0.6, "TLT": 0.4}, window="1y")]
    wrong_conf = [_tool("portfolio_risk", weights={"SPY": 0.6, "TLT": 0.4}, confidence=0.99)]
    assert grade_trajectory(item, _run("", tools=right), True)["tool_args_ok"] is True
    assert grade_trajectory(item, _run("", tools=dates), True)["tool_args_ok"] is True   # equivalent valid path
    for tools in (wrong_weights, wrong_window, wrong_conf):
        t = grade_trajectory(item, _run("", tools=tools), True)
        assert t["required_tools_ok"] is True and t["tool_args_ok"] is False


def test_tool_arguments_alternative_path():
    item = _item("B03-p1")
    alt = [_tool("get_filing_section", ticker="AAPL", form="10-K", item="risk_factors")]
    wrong = [_tool("search_filings", tickers="MSFT", query="China")]
    assert grade_trajectory(item, _run("", tools=alt), True)["tool_args_ok"] is True
    assert grade_trajectory(item, _run("", tools=wrong), True)["tool_args_ok"] is False


def test_wrong_args_make_success_corrupt():
    item = _item("B07-p1")
    tools = [_tool("get_financials", ticker="JPM", statement="income", period="FY2025", concept="eps_diluted"),
             _tool("compute_multiple", ticker="JPM", multiple="pe", value=12.0)]
    g = grade(item, _run("JPMorgan's trailing P/E is 17.1x (FY2025 10-K diluted EPS, latest price).", tools=tools))
    assert g["success"] and g["trajectory"]["tool_args_ok"] is False and g["corrupt_success"] is True
    assert call_args_ok("compute_multiple", {"ticker": "JPM", "multiple": "pe", "value": 20.02},
                        {"ticker": "JPM", "multiple": "pe", "value": {"approx": 20.02, "rel": 0.005}})


# ---------------------------------------------------------------- strict judge parsing

def _judge(required, prohibited, reasoning="r"):
    return json.dumps({"reasoning": reasoning, "required": required, "prohibited": prohibited})


ANSWER = "Greater China is a reportable segment. Most manufacturing is in China mainland. Tariffs are a risk."


def _req(n=3, met=True, quotes=None):
    quotes = quotes or ["Greater China is a reportable segment", "Most manufacturing is in China mainland",
                        "Tariffs are a risk"]
    return [{"claim": i, "met": met, "quote": quotes[i - 1] if met else ""} for i in range(1, n + 1)]


def _pro(n=2):
    return [{"claim": i, "made": False, "quote": ""} for i in range(1, n + 1)]


def test_judge_strict_accepts_valid_reply():
    out = parse(_judge(_req(), _pro()), 3, 2, ANSWER)
    assert out.get("pass") is True and "error" not in out


@pytest.mark.parametrize("reply,why", [
    (_judge([{"claim": i, "met": "true", "quote": "Tariffs are a risk"} for i in (1, 2, 3)], _pro()), "string booleans"),
    (_judge(_req(), [{"claim": 1, "made": "false", "quote": ""}, {"claim": 2, "made": False, "quote": ""}]), "string made"),
    (_judge(_req(n=2), _pro()), "missing required claim"),
    (_judge(_req(), _pro(n=1)), "missing prohibited claim"),
    (_judge(_req() + [{"claim": 4, "met": True, "quote": "Tariffs are a risk"}], _pro()), "extra claim"),
    (_judge([_req()[0], _req()[0], _req()[2]], _pro()), "duplicate claim"),
    (_judge(_req(quotes=["Greater China is a reportable segment", "", "Tariffs are a risk"]), _pro()), "missing quote"),
    (_judge(_req(quotes=["Greater China is a reportable segment", "Apple builds everything in Vietnam",
                         "Tariffs are a risk"]), _pro()), "fabricated quote"),
    (_judge(_req(), [{"claim": 1, "made": True, "quote": "Apple will grow 20%"}, {"claim": 2, "made": False, "quote": ""}]),
     "fabricated prohibited quote"),
    ('{"reasoning": "r", "required": "all met", "prohibited": []}', "wrong type"),
    ("I think it passes.", "no JSON"),
    ('[1, 2, 3]', "not an object"),
])
def test_judge_strict_rejects(reply, why):
    out = parse(reply, 3, 2, ANSWER)
    assert "error" in out and out.get("pass") is None, why


def test_judge_unmet_claim_needs_no_quote_and_fails():
    req = _req()
    req[1] = {"claim": 2, "met": False, "quote": ""}
    out = parse(_judge(req, _pro()), 3, 2, ANSWER)
    assert out.get("pass") is False and "error" not in out


# ---------------------------------------------------------------- P1: validity and cost controls

def test_pilot_is_representative_and_reduced_plan_is_eleven():
    from evals import run as runner
    pilot = dataset.load(ids=runner.PILOT_ITEMS)
    assert {i.complexity for i in pilot} == set(dataset.COMPLEXITIES)
    assert len(runner.one_formulation(dataset.load())) == 11
    assert all(i.id.endswith("-p1") for i in runner.one_formulation(dataset.load()))


def test_end_to_end_success_counts_infrastructure_failures():
    from evals import metrics
    rows = [{"config": "C1", "item_id": "x", "base_id": "b", "complexity": "simple_fact", "grading": "code",
             "grade": {"operational": True, "success": True}},
            {"config": "C1", "item_id": "x", "base_id": "b", "complexity": "simple_fact", "grading": "code",
             "grade": {"operational": False, "success": False}}]
    assert metrics.success_rate(metrics.per_item(rows), "C1") == 1.0
    assert metrics.success_rate(metrics.per_item(rows, end_to_end=True), "C1") == 0.5


def test_cost_counts_failed_and_superseded_spend():
    from evals import metrics
    u = lambda t: {"total_tokens": t, "input_tokens": t, "output_tokens": 0, "model_calls": 1, "cost_usd": t / 1000}
    rows = [{"config": "C1", "grade": {"operational": True, "success": True, "trajectory": {}}, "usage": u(100),
             "usage_all_attempts": u(150), "seconds": 2.0, "seconds_all_attempts": 5.0},
            {"config": "C1", "grade": {"operational": False, "success": False, "trajectory": {}}, "usage": u(40),
             "usage_all_attempts": u(40), "seconds": 1.0, "seconds_all_attempts": 1.0}]
    superseded = [{"config": "C1", "item_id": "x", "usage_all_attempts": u(60)}]
    k = metrics.cost_summary(rows, "C1", superseded)
    assert k["actual_tokens"] == 250 and k["tokens_per_success"] == 250 and k["cost_per_success_usd"] == pytest.approx(0.25)
    assert k["latency_mean_s"] == 2.0 and k["user_latency_mean_s"] == 3.0
    assert k["conditional_success"] == 1.0 and k["end_to_end_success"] == 0.5


def test_ablation_pairs_isolate_one_component():
    from evals.configs import ABLATION_PAIRS, CONFIGS
    assert ("C2", "C5", "revision loop (C5 is an ablation of C2)") in ABLATION_PAIRS
    assert CONFIGS["C5"]["env"] == CONFIGS["C2"]["env"] and CONFIGS["C5"]["max_revisions"] == 0
    assert "C2 ablation" in CONFIGS["C5"]["label"]


def test_budget_meters_every_call_and_guard_refuses(tmp_path):
    from agent import telemetry
    from evals.budget import Budget, BudgetExceeded
    ledger = tmp_path / "ledger.jsonl"
    with Budget(max_tokens=100, ledger=ledger, label="t").install() as b:
        telemetry.record_call(model="m", input_tokens=60, output_tokens=50, error=None)   # no collector open
        telemetry.record_call(model="m", input_tokens=None, output_tokens=None, error=None)
        assert b.tokens == 110 and b.calls_missing_usage == 1
        with pytest.raises(BudgetExceeded):
            telemetry.before_call()
    telemetry.before_call()                                   # uninstalled: nothing refuses
    line = json.loads(ledger.read_text())
    assert line["tokens"] == 110 and line["calls_missing_usage"] == 1
    total = Budget(max_total_tokens=150, ledger=ledger)
    total.meter({"model": "m", "input_tokens": 30, "output_tokens": 20})
    assert "cumulative" in (total.exhausted() or "")      # 110 in the ledger + 50 now


def test_dry_run_budget_writes_no_ledger(tmp_path):
    from agent import telemetry
    ledger = tmp_path / "ledger.jsonl"
    from evals.budget import Budget
    with Budget(ledger=ledger, dry_run=True).install():
        telemetry.record_call(model="m", input_tokens=1, output_tokens=1, error=None)
    assert not ledger.exists()


def test_nested_collectors_forward_to_parent():
    from agent import telemetry
    with telemetry.collect() as outer:
        with telemetry.collect() as inner:
            telemetry.record_call(model="m", input_tokens=1, output_tokens=1, error=None)
    assert len(inner.calls) == 1 and len(outer.calls) == 1


def test_dry_run_and_paid_results_never_mix(tmp_path):
    from evals import run as runner
    from evals.judge import judge_dir
    runner.meta(tmp_path, ["A"], 1, dataset.DEFAULT, dry_run=True)
    with pytest.raises(SystemExit):
        runner.meta(tmp_path, ["A"], 1, dataset.DEFAULT, dry_run=False)   # paid run into a dry folder
    (tmp_path / "runs.jsonl").write_text("")
    with pytest.raises(SystemExit):
        judge_dir(tmp_path, "J5", 1, model=object(), dry_run=False)        # real judge on fake answers
    paid = tmp_path / "paid"
    paid.mkdir()
    runner.meta(paid, ["A"], 1, dataset.DEFAULT, dry_run=False)
    (paid / "runs.jsonl").write_text("")
    with pytest.raises(SystemExit):
        judge_dir(paid, "J5", 1, model=object(), dry_run=True)             # scripted judge on paid answers


def test_judge_dir_stops_at_budget(tmp_path, monkeypatch):
    from evals import run as runner
    from evals.budget import Budget
    from evals.judge import judge_dir
    monkeypatch.setattr(runner, "_dispatch", lambda config, item: {"answer": "Apple sells in China.", "detail": {}})
    runner.meta(tmp_path, ["A"], 2, dataset.DEFAULT)
    runner.execute(["A"], dataset.load(ids=["B03-p1"]), 2, tmp_path, 1, 600)
    budget = Budget(max_tokens=0, ledger=None)
    out = judge_dir(tmp_path, "J5", 1, model=object(), budget=budget)
    assert not out.exists() or out.read_text() == ""                       # nothing started
