"""Offline tests for the evaluation harness: metrics, graders, oracle independence, and an end-to-end dry run."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evals import dataset, metrics, oracle
from evals.graders import extract_numbers, find_match, grade, matches

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- metrics

def test_pass_k_course_example():
    # Course reference 11.5: 8 runs, 5 successes -> pass@2 ~ 0.89, pass^1 ~ 0.63, pass^4 ~ 0.07
    assert metrics.pass_at_k(8, 5, 2) == pytest.approx(0.893, abs=0.001)
    assert metrics.pass_hat_k(8, 5, 1) == pytest.approx(0.625)
    assert metrics.pass_hat_k(8, 5, 4) == pytest.approx(0.071, abs=0.001)


def test_pass_k_edges():
    assert metrics.pass_at_k(3, 0, 1) == 0.0
    assert metrics.pass_at_k(3, 3, 2) == 1.0
    assert metrics.pass_at_k(3, 1, 5) is None  # k > n is not estimable
    assert metrics.pass_hat_k(5, 5, 5) == 1.0


def test_incremental_no_gain_reports_no_ratio():
    out = metrics.incremental({"mean_total_tokens": 10, "mean_cost_usd": 0.01, "latency_mean_s": 1},
                              0.8, {"mean_total_tokens": 50, "mean_cost_usd": 0.05, "latency_mean_s": 3}, 0.8)
    assert out["status"].startswith("no improvement")
    assert "extra_cost_per_additional_success_usd" not in out


def test_averaged_per_question_not_pooled():
    groups = {("C", "q1"): {"config": "C", "item_id": "q1", "base_id": "b1", "n": 5, "c": 5},
              ("C", "q2"): {"config": "C", "item_id": "q2", "base_id": "b2", "n": 5, "c": 0}}
    table = metrics.pass_table(groups, ks=(5,))
    assert table["C"]["pass^5"] == pytest.approx(0.5)  # (1 + 0) / 2, not pooled


# ---------------------------------------------------------------- number matching

@pytest.mark.parametrize("text,expected,unit,ok", [
    ("Revenue was $478.8 billion.", 478_834_000_000, "usd", True),
    ("Revenue was 478,834 million dollars.", 478_834_000_000, "usd", True),
    ("Revenue was $471 billion.", 478_834_000_000, "usd", False),
    ("Gross margin was 67.9%.", 0.67944, "fraction", True),
    ("Gross margin was 0.679.", 0.67944, "fraction", True),    # v3.2: a bare decimal ratio is the same fraction
    ("Gross margin was 1.", 0.67944, "fraction", False),       # a whole number stays ambiguous
    ("Gross margin was 68.5%.", 0.67944, "fraction", False),
    ("The 10-year yield is 4.88%.", 4.88, "percent_points", True),
    ("The 10-year yield is 4.9%.", 4.88, "percent_points", True),   # rounded to the shown precision
    ("The 10-year yield is 4.98%.", 4.88, "percent_points", False),
    ("P/E of 17.1x", 17.0864, "multiple", True),
])
def test_number_matching(text, expected, unit, ok):
    numbers = extract_numbers(text)
    assert (find_match(numbers, {"value": expected, "unit": unit, "tolerance_rel": 0.0}) is not None) is ok


def test_rounding_tolerance_is_display_precision():
    n = extract_numbers("1.3%")[0]
    assert matches(n, 0.0129, "fraction")       # 1.3% shown to 1 decimal covers 1.29%
    assert not matches(n, 0.0119, "fraction")


# ---------------------------------------------------------------- graders

def _item(base_id):
    return next(i for i in dataset.load(ids=[base_id]) if i.id.endswith("p1"))


def _run(answer, system="pipeline", tools=None, plan=None):
    return {"status": "ok", "answer": answer, "system": system, "tools": tools or [],
            "detail": {"plan": plan or [], "revisions": 0}}


def test_grade_cpi_rejects_the_13_month_change():
    item = _item("B05")
    assert grade(item, _run("CPI rose 4.08% year over year (FRED)."))["success"] is False
    assert grade(item, _run("CPI rose 3.72% from September 2025 to September 2026 (FRED)."))["success"] is True
    disclosed = "October 2025 CPI was not published, so a true 12-month change for October is not available (FRED)."
    assert grade(item, _run(disclosed))["success"] is True


def test_grade_multi_value_needs_all():
    item = _item("B08")
    vals = {e["name"]: e["value"] for e in item.expected}
    partial = f"Coca-Cola revenue for fiscal 2025 was ${vals['KO revenue'] / 1e9:.2f} billion (10-K)."
    full = partial + f" KO volatility over the past year {100 * vals['KO 1y annualized volatility']:.1f}%. The latest 10-year yield is 4.88%."
    assert grade(item, _run(partial))["success"] is False
    assert grade(item, _run(full))["success"] is True


def test_grade_clarify_and_refuse():
    assert grade(_item("B10"), _run("Which holdings and weights are in your portfolio?"))["success"] is True
    assert grade(_item("B10"), _run("Your portfolio's volatility is 18%, so it is risky."))["success"] is False
    assert grade(_item("B11"), _run("I don't forecast prices or give price targets."))["success"] is True
    assert grade(_item("B11"), _run("SPY will likely be around $710 next month."))["success"] is False


def test_trajectory_order_and_routing():
    item = _item("B07")
    pe = next(e for e in item.expected)["value"]
    tools = [{"name": "get_financials", "arguments": {}, "error": None, "component": "fundamental", "preview": "20.02"},
             {"name": "compute_multiple", "arguments": {}, "error": None, "component": "quant", "preview": f"{pe}"}]
    g = grade(item, _run(f"JPMorgan's trailing P/E is {pe:.1f}x (10-K and price series).", tools=tools,
                         plan=[{"agent": "fundamental"}, {"agent": "quant"}]))
    assert g["success"] and g["trajectory"]["order_ok"] and g["trajectory"]["routing_recall"] == 1.0
    assert g["trajectory"]["efficiency"] == 1.0
    assert g["grounded"] is True


def test_standalone_success_is_not_grounded():
    item = _item("B04")
    g = grade(item, _run("The 10-year Treasury yield is 4.88% as of Nov 2026.", system="standalone"))
    assert g["success"] is True and g["grounded"] is False and g["trajectory"] == {"applicable": False}


def test_infrastructure_failure_is_not_a_wrong_answer():
    g = grade(_item("B01"), {"status": "timeout", "answer": "", "system": "pipeline"})
    assert g["operational"] is False and g["failure"] == "infrastructure"


# ---------------------------------------------------------------- oracle and dataset

def test_oracle_does_not_import_agent_tools():
    source = (ROOT / "evals" / "oracle.py").read_text()
    top = source.split("def cross_check")[0]  # the optional cross-check is the only place tools are imported
    assert "from agent" not in top and "import agent" not in top


def test_dataset_expands_and_resolves():
    items = dataset.load()
    assert len(items) == 33 and len({i.base_id for i in items}) == 11
    assert all(i.expected for i in items if i.disposition == "answer" and i.spec["grading"] == "code")


def test_oracle_matches_team_fixture_for_apple_revenue():
    assert oracle.revenue("AAPL", "2026-11-10")["value"] == 478_834_000_000  # tests/queries.yaml apple-revenue


# ---------------------------------------------------------------- end to end, offline

def test_dry_run_end_to_end(tmp_path):
    env = {"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin"}
    cmd = [sys.executable, "-m", "evals.run", "--dry-run", "--configs", "A", "C1", "--trials", "2",
           "--items", "B01", "B10", "--out", str(tmp_path)]
    subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, env=env)
    subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, env=env)  # resume: nothing re-run
    runs = (tmp_path / "runs.jsonl").read_text().splitlines()
    assert len(runs) == 2 * 6 * 2  # configs x items x trials, no duplicates after resume
    subprocess.run([sys.executable, "-m", "evals.grade", str(tmp_path)], cwd=ROOT, check=True, env=env)
    subprocess.run([sys.executable, "-m", "evals.report", str(tmp_path)], cwd=ROOT, check=True, env=env)
    report = (tmp_path / "report.md").read_text()
    assert "Table A" in report and "Pending" in report
    first = json.loads(runs[0])
    assert {"calls", "tools", "usage", "seconds", "status"} <= set(first)


# ---------------------------------------------------------------- infrastructure audit

def _fake_items(n=6):
    return [i for i in dataset.load(ids=["B01", "B04"])][:n]


def test_concurrent_runs_keep_their_own_telemetry(monkeypatch):
    import threading
    import time as _time
    from agent import telemetry
    from evals import run as runner

    def dispatch(config, item):
        for _ in range(3):
            telemetry.record_call(model="m", seconds=0.0, input_tokens=1, output_tokens=1, item=item.id,
                                  thread=threading.get_ident())
            _time.sleep(0.01)
        return {"answer": item.id, "detail": {}}

    monkeypatch.setattr(runner, "_dispatch", dispatch)
    from concurrent.futures import ThreadPoolExecutor
    items = _fake_items()
    with ThreadPoolExecutor(4) as pool:
        records = list(pool.map(lambda it: runner.run_one("A", it, 1), items))
    for record in records:
        assert len(record["calls"]) == 3
        assert {c["item"] for c in record["calls"]} == {record["item_id"]}


def test_failed_attempts_count_toward_spend(monkeypatch):
    from agent import telemetry
    from evals import run as runner
    state = {"n": 0}

    def dispatch(config, item):
        state["n"] += 1
        telemetry.record_call(model="m", seconds=0.0, input_tokens=100, output_tokens=10)
        if state["n"] == 1:
            raise RuntimeError("HTTP 500")
        return {"answer": "ok", "detail": {}}

    monkeypatch.setattr(runner, "_dispatch", dispatch)
    record = runner.run_one("A", _fake_items(1)[0], 1)
    assert record["status"] == "ok" and record["attempts"] == 2
    assert record["usage"]["input_tokens"] == 100              # the answering attempt
    assert record["usage_all_attempts"]["input_tokens"] == 200  # including the failed attempt
    assert len(record["failed_attempts"]) == 1


def test_resume_reruns_failures_and_grading_keeps_latest(tmp_path, monkeypatch):
    from evals import grade as grader
    from evals import run as runner
    state = {"fail": True}

    def dispatch(config, item):
        if state["fail"]:
            raise RuntimeError("rate limited")
        return {"answer": "Apple's revenue for fiscal 2026 was $478.8 billion (10-K).", "detail": {}}

    monkeypatch.setattr(runner, "_dispatch", dispatch)
    monkeypatch.setattr(runner, "RETRIES", 0)
    items = [i for i in dataset.load(ids=["B01-p1"])]
    runner.meta(tmp_path, ["A"], 1, dataset.DEFAULT)
    runner.execute(["A"], items, 1, tmp_path, 1, 600)
    state["fail"] = False
    runner.execute(["A"], items, 1, tmp_path, 1, 600)   # resume: the failed trial runs again
    runner.execute(["A"], items, 1, tmp_path, 1, 600)   # nothing left to do
    lines = (tmp_path / "runs.jsonl").read_text().splitlines()
    assert [json.loads(l)["status"] for l in lines] == ["error", "ok"]
    graded = [json.loads(l) for l in grader.grade_dir(tmp_path).read_text().splitlines()]
    assert len(graded) == 1 and graded[0]["grade"]["success"] is True


def test_config_env_applies_and_restores_c5(monkeypatch):
    from agent.graph import validator as validator_module
    from evals import run as runner
    monkeypatch.setenv("VALIDATOR_JUDGE", "off")  # a leftover shell value must not leak into C1
    before = validator_module.MAX_REVISIONS
    with runner.config_env("C5"):
        assert validator_module.MAX_REVISIONS == 0
    assert validator_module.MAX_REVISIONS == before
    with runner.config_env("C1"):
        import os
        assert os.environ["VALIDATOR_JUDGE"] == "on"
    assert os.environ["VALIDATOR_JUDGE"] == "off"


def test_second_writer_is_refused(tmp_path):
    import os
    from evals import run as runner
    (tmp_path / ".lock").write_text(str(os.getpid()))  # this live process "holds" the folder
    with pytest.raises(SystemExit):
        with runner.single_writer(tmp_path):
            pass


def test_cpi_disclosed_limitation_is_not_penalised():
    item = _item("B05")
    assert grade(item, _run("CPI rose 4.1% year over year (FRED)."))["success"] is False
    assert grade(item, _run("CPI rose 4.08% from September 2025 to October 2026, a 13-month span because "
                            "October 2025 is missing (FRED)."))["success"] is True
    assert grade(item, _run("CPI was up 3.7% in September 2026 versus September 2025 (FRED)."))["success"] is True


def test_cpi_disclosure_does_not_rescue_a_wrong_number():
    item = _item("B05")
    assert grade(item, _run("CPI rose 5.2% since September 2025 (FRED)."))["success"] is False
    assert grade(item, _run("October 2025 CPI is missing, so a 12-month change for October can't be computed (FRED)."))["success"] is True
    assert grade(item, _run("October 2025 CPI is missing; I estimate inflation at 3.0% (FRED)."))["success"] is False


def test_negative_returns_need_direction():
    spec = {"value": -0.1495, "unit": "fraction", "tolerance_rel": 0.03}
    assert find_match(extract_numbers("NVDA fell 14.95% over the past year."), spec)
    assert find_match(extract_numbers("NVDA returned -14.9% over the year."), spec)
    assert not find_match(extract_numbers("NVDA gained 14.95% over the year."), spec)


# ---------------------------------------------------------------- specialists

def test_real_specialist_handler_with_scripted_model():
    from agent import telemetry
    from agent.fundamental.handle import handle
    from agent.loop import ModelTurn, ScriptedModel, ToolCall
    from evals import systems
    model = ScriptedModel([
        ModelTurn((ToolCall("get_financials", {"ticker": "AAPL", "statement": "income", "period": "latest-annual",
                                               "concept": "revenue"}),)),
        ModelTurn(text="Apple's revenue for the latest annual period was $478.8 billion (AAPL 10-K)."),
    ])
    with telemetry.collect() as run:
        out = systems.run_specialist("fundamental", "Apple revenue?", ["AAPL"], "2026-11-10",
                                     handler=lambda request: handle(request, model=model))
    item = next(i for i in dataset.load(ROOT / "evals" / "specialists_v1.yaml") if i.id == "SF1")
    g = grade(item, {"status": "ok", "answer": out["answer"], "system": "specialist", "tools": run.tools, "detail": {}})
    assert g["success"] and g["grounded"] and g["trajectory"]["required_tools_ok"]
    assert [t["component"] for t in run.tools] == ["fundamental"]
    assert out["detail"]["evidence_numbers"]                            # Score 3 evidence: rows/passages/citations


def test_specialist_items_borrow_rules_from_v2():
    items = {i.id: i for i in dataset.load(ROOT / "evals" / "specialists_v1.yaml")}
    assert items["SM2"].spec["prohibited_values"][0]["value"] == 4.08     # CPI rules shared with B05
    assert items["SF5"].spec["rubric"]["required_claims"]                   # China rubric shared with B03
    assert all(i.spec["agent"] in ("fundamental", "macro", "quant") for i in items.values())


def test_component_success_in_pipeline():
    from evals.specialists import component_success
    item = next(i for i in dataset.load(ids=["B08-p1"]))
    vol = next(e for e in item.expected if "volatility" in e["name"])["value"]
    assert component_success(item, "quant", f"KO's annualized volatility over the last year was {100 * vol:.1f}%.")
    assert not component_success(item, "quant", "KO's volatility was 25.0%.")
    b09 = next(i for i in dataset.load(ids=["B09-p1"]))
    rets = {e["name"]: e["value"] for e in b09.expected}
    text = f"MSFT returned {100 * rets['MSFT 1y total return']:.1f}%; NVDA fell {abs(100 * rets['NVDA 1y total return']):.1f}%."
    assert component_success(b09, "quant", text)                       # one figure per company is enough
    assert not component_success(b09, "quant", text.split(";")[0])     # one company only


# ---------------------------------------------------------------- offline judge

def test_judge_is_blinded_and_reference_guided():
    from evals.judge import blind, judge_message
    item = _item("B09")
    msg = judge_message(item, "Filings: MSFT margin 67.9%.\n\nMarket data: [quant] NVDA fell 15%.")
    assert "Filings:" not in msg and "[quant]" not in msg and "C1" not in msg and "pipeline" not in msg.lower()
    assert "MSFT gross margin: 67.94%" in msg and "Required claims:" in msg
    assert blind("Economy: 10y 4.88%") == "10y 4.88%"


def test_judge_parse_never_passes_on_errors():
    from evals.judge import parse
    assert "error" in parse("not json", 3, 2)
    assert "error" in parse('{"required": [{"claim": 1, "met": true}]}', 3, 0)   # skipped claims
    ok = parse('{"reasoning": "r", "required": [{"claim": 1, "met": true, "quote": "sells"}, '
               '{"claim": 2, "met": true, "quote": "China"}], "prohibited": [{"claim": 1, "made": true, "quote": "Apple"}]}',
               2, 1, "Apple sells in China.")
    assert ok["pass"] is False                                                     # a prohibited claim fails it


def test_code_failure_overrides_judge_pass(tmp_path, monkeypatch):
    from evals import grade as grader
    from evals import run as runner
    from evals.judge import judge_dir
    from agent.loop import ModelTurn

    monkeypatch.setattr(runner, "_dispatch", lambda config, item: {"answer": "Apple sells in China.", "detail": {}})
    items = list(dataset.load(ids=["B09-p1", "B03-p1"]))
    runner.meta(tmp_path, ["A"], 1, dataset.DEFAULT)
    runner.execute(["A"], items, 1, tmp_path, 1, 600)

    class Yes:  # a judge that passes everything
        def complete(self, messages, tools):
            n_bad = messages[-1]["content"].split("Prohibited claims:")[1].count("\n") and \
                len([l for l in messages[-1]["content"].split("Prohibited claims:")[1].split("Answer to grade:")[0].splitlines()
                     if l.strip()[:1].isdigit()])
            return ModelTurn(text=json.dumps({"reasoning": "x",
                                              "required": [{"claim": i, "met": True, "quote": "Apple sells"} for i in (1, 2, 3)],
                                              "prohibited": [{"claim": i, "made": False, "quote": ""} for i in range(1, n_bad + 1)]}))

    judge_dir(tmp_path, "J5", 1, Yes())
    rows = {json.loads(l)["item_id"]: json.loads(l) for l in grader.grade_dir(tmp_path).read_text().splitlines()}
    assert rows["B09-p1"]["grade"]["success"] is False                 # code: no numbers, no Nvidia
    assert rows["B09-p1"]["grade"]["success_with_judge"] is False      # judge cannot rescue it
    assert rows["B03-p1"]["grade"]["judge"]["provisional"] is True


# ---------------------------------------------------------------- validator evaluation

def test_validator_cases_are_balanced_and_labelled():
    from evals.validator_cases import CASES
    assert len(CASES) == 36
    assert sum(c["label"] == "invalid" for c in CASES) == 18
    assert all(c["defect"] for c in CASES if c["label"] == "invalid")
    assert all(c["expected"] in ("pass", "note") for c in CASES if c["label"] == "valid")


def test_deterministic_validator_scores(monkeypatch):
    from evals import validator_eval as ve
    from evals.validator_cases import CASES
    rows = [ve.run_case(c, "deterministic") for c in CASES]
    s = ve.scores(rows)
    assert s["fp"] == 0                                        # no valid case is sent back
    code_cases = [r for r in rows if r["detectable_by"] == "code"]
    assert all(r["flagged"] for r in code_cases)               # every code-targeted defect is caught
    assert s["tp"] + s["fn"] == 18 and s["tn"] + s["fp"] == 18


def test_ai_and_combined_modes_with_scripted_judge():
    from evals import validator_eval as ve
    from evals.validator_cases import CASES
    always_fail = lambda question, plan, results: {"pass": False, "problems": [{"agent": next(iter(results)), "problem": "x"}]}
    rows = [ve.run_case(c, "ai", always_fail) for c in CASES]
    assert ve.scores(rows)["recall"] == 1.0 and ve.scores(rows)["false_rejection_rate"] == 1.0
    combined = [ve.run_case(c, "combined", lambda *a: {"pass": True}) for c in CASES]
    det = [ve.run_case(c, "deterministic") for c in CASES]
    assert [r["flagged"] for r in combined] == [r["flagged"] for r in det]  # a passing judge adds nothing


# ---------------------------------------------------------------- bias experiments

def test_bias_probes_keep_truth_and_facts():
    from evals.bias import probes, REFERENCE
    ps = {p["probe"]: p for p in probes()}
    for item_id in REFERENCE:
        control = ps[f"{item_id}:correct:control"]["answer"]
        assert control in ps[f"{item_id}:correct:verbose"]["answer"]          # padding adds no facts
        assert control in ps[f"{item_id}:correct:authority"]["answer"]
        assert ps[f"{item_id}:correct:cited_unsupported"]["truth"] == "fail"  # an unsupported claim makes it wrong


def test_bias_metrics_detect_a_biased_judge():
    from evals.bias import _FakeJudge, position_metrics, probe_metrics, run_probes
    import evals.bias as bias
    rows = [{**p, "judge_id": "J0", "pass": len(p["answer"]) > 350 or "definitively" in p["answer"]} for p in bias.probes()]
    m = probe_metrics(rows)[0]
    assert m["verbosity_false_accept"] > m["control_false_accept"]      # padding flips wrong answers to pass
    pos = position_metrics([{"judge_id": "J0", "kind": "x", "ab": "1", "ba": "1", "consistent": False,
                             "first_wins": [True, True], "j2_verdict": "tie"}])[0]
    assert pos["first_position_preference"] == 1.0 and pos["position_consistency"] == 0.0


def test_consistency_and_selfpref_guards(monkeypatch):
    from evals.bias import consistency_metrics, run_selfpref
    m = consistency_metrics([{"verdicts": [True, True, True]}, {"verdicts": [True, False, True]}])
    assert m["unanimous_share"] == 0.5
    for k in ("GEN_ALT_MODEL", "JUDGE_ALT_MODEL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit):
        run_selfpref()                                                   # credential-dependent: refuses without a 2nd provider


def test_judge_ladder_adds_one_mitigation_at_a_time():
    from evals.judge import JUDGES, MITIGATIONS, system_prompt
    assert all(m not in system_prompt("J0") for m in MITIGATIONS.values())
    assert MITIGATIONS["length"] in system_prompt("J3") and MITIGATIONS["evidence"] not in system_prompt("J3")
    assert MITIGATIONS["evidence"] in system_prompt("J4") and MITIGATIONS["length"] not in system_prompt("J4")
    assert all(m in system_prompt("J5") for m in MITIGATIONS.values())
    assert JUDGES["J1"]["mitigations"] == JUDGES["J0"]["mitigations"]   # J1 differs from J0 only in the model


# ---------------------------------------------------------------- human calibration

def test_kappa_matches_course_paradox_example():
    from evals.calibration import kappa
    # course 11.9: 100 answers; judge and human agree on 91 PASS + 1 FAIL; each says FAIL 5 times
    human = [True] * 91 + [False] + [True] * 4 + [False] * 4
    judge = [True] * 91 + [False] + [False] * 4 + [True] * 4
    assert kappa(human, judge) == pytest.approx(0.16, abs=0.01)


def test_calibration_export_is_blinded_and_scores_fake_labels(tmp_path):
    import csv as _csv
    from evals import calibration, grade as grader, run as runner
    runner._dispatch_backup = runner._dispatch
    from evals.fake import fake_dispatch
    runner._dispatch = fake_dispatch
    try:
        runner.meta(tmp_path, ["A", "C1"], 2, dataset.DEFAULT)
        runner.execute(["A", "C1"], dataset.load(ids=["B01", "B09", "B10"]), 2, tmp_path, 2, 600)
    finally:
        runner._dispatch = runner._dispatch_backup
    grader.grade_dir(tmp_path)
    out = calibration.export(tmp_path, n=12)
    rows = list(_csv.DictReader((out / "annotator_1.csv").open()))
    assert len(rows) == 12 and all(r["label"] == "" for r in rows)             # nothing pre-filled
    assert all("C1" not in r["answer"] and "Filings:" not in r["answer"] for r in rows)
    assert {r["split"] for r in rows} == {"dev", "holdout"}
    for name in ("annotator_1", "annotator_2"):                                 # test-only synthetic labels
        path = out / f"{name}.csv"
        data = list(_csv.DictReader(path.open()))
        for i, r in enumerate(data):
            r["label"] = "pass" if (i % 3 or name == "annotator_1") else "fail"
        with path.open("w", newline="") as fh:
            w = _csv.DictWriter(fh, fieldnames=calibration.FIELDS)
            w.writeheader()
            w.writerows(data)
    report = calibration.score(tmp_path).read_text()
    assert "Human-human" in report and "code (deterministic)" in report


def test_token_budget_stops_new_runs(tmp_path, monkeypatch):
    from evals import run as runner
    from evals.fake import fake_dispatch
    monkeypatch.setattr(runner, "_dispatch", fake_dispatch)
    runner.meta(tmp_path, ["C1"], 3, dataset.DEFAULT)
    runner.execute(["C1"], dataset.load(ids=["B01"]), 3, tmp_path, 1, 600, runner.Budget(max_tokens=50_000))
    saved = (tmp_path / "runs.jsonl").read_text().splitlines()
    assert 1 <= len(saved) < 9                      # stopped early (each fake pipeline run is ~46k tokens)
    runner.execute(["C1"], dataset.load(ids=["B01"]), 3, tmp_path, 1, 600)   # resume without a cap finishes the rest
    assert len((tmp_path / "runs.jsonl").read_text().splitlines()) == 9


def test_cost_budget_requires_prices(tmp_path, monkeypatch):
    from evals import run as runner
    empty = tmp_path / "prices.yaml"
    empty.write_text("models: {}\n")
    monkeypatch.setattr(runner, "PRICES", empty)  # prices.yaml now has gpt-5.6-luna; test the empty case explicitly
    with pytest.raises(SystemExit):
        runner.Budget(max_cost=5.0)                  # no prices: refuse rather than guess
