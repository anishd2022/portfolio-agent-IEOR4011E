"""Evaluate the runtime validator on labelled specialist outputs (evals/validator_cases.py).

    python -m evals.validator_eval --mode deterministic        # free: code checks only (VALIDATOR_JUDGE=off)
    python -m evals.validator_eval --mode ai --repeats 3       # paid: the AI content judge alone, 36 x 3 calls
    python -m evals.validator_eval --mode combined --repeats 3 # paid: what the validator does in C1
    python -m evals.validator_eval --report                    # tables from every saved mode
    python -m evals.validator_eval --recovery evals/results/prelim   # end-to-end recovery from saved pipeline runs

A case is "flagged" when the validator, on the first round, would send work back (feedback) or records a failed
check. Positive class = invalid. Metrics: precision, recall, F1, false acceptance rate (invalid not flagged /
invalid), false rejection rate (valid flagged / valid), and detection by defect type. Labels come from construction
(validator_cases.py), never from the validator.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

from agent import loop, telemetry
from evals.validator_cases import CASES

OUT = Path(__file__).resolve().parent / "results" / "validator"


def run_case(case: dict, mode: str, judge=None) -> dict:
    from agent.graph import validator as v

    state = {"question": case["question"], "as_of": case["as_of"], "plan": case["plan"],
             "results": case["results"], "revisions": 0}
    saved = os.environ.get("VALIDATOR_JUDGE")
    try:
        return _run(case, mode, judge, state, v)
    finally:
        if saved is None:
            os.environ.pop("VALIDATOR_JUDGE", None)
        else:
            os.environ["VALIDATOR_JUDGE"] = saved


def _run(case, mode, judge, state, v) -> dict:
    with telemetry.collect() as calls:
        if mode == "deterministic":
            os.environ["VALIDATOR_JUDGE"] = "off"
            out = v.validate(state)
            flagged, reasons = _flagged(out)
        elif mode == "combined":
            os.environ["VALIDATOR_JUDGE"] = "on"
            out = v.validate(state, judge=judge)
            flagged, reasons = _flagged(out)
        elif mode == "ai":  # the content judge alone, on every case (no code checks in front of it)
            j = judge or v.model_judge()
            raw = j(case["question"], case["plan"], {k: v._as_dict(r) for k, r in case["results"].items()})
            try:
                data = raw if isinstance(raw, dict) else v._load_json(raw)
                flagged = data.get("pass") is not True
                reasons = [p.get("problem", "") for p in data.get("problems") or [] if isinstance(p, dict)]
            except Exception as exc:  # unreadable judge reply: counted as not flagged, and reported
                flagged, reasons = False, [f"unreadable judge reply: {exc}"]
        else:
            raise ValueError(mode)
    return {"id": case["id"], "label": case["label"], "expected": case["expected"], "defect": case["defect"],
            "detectable_by": case["detectable_by"], "mode": mode, "flagged": flagged, "reasons": reasons,
            "model_calls": len(calls.calls),
            "tokens": sum((c.get("input_tokens") or 0) + (c.get("output_tokens") or 0) for c in calls.calls)}


def _flagged(out: dict) -> tuple[bool, list[str]]:
    feedback = out.get("feedback") or []
    fails = [f"{c['agent']}:{c['check']}" for c in (out.get("validation") or {}).get("checks", []) if c["status"] == "fail"]
    return bool(feedback or fails), list(feedback) or fails


def scores(rows: list[dict]) -> dict:
    tp = sum(1 for r in rows if r["label"] == "invalid" and r["flagged"])
    fn = sum(1 for r in rows if r["label"] == "invalid" and not r["flagged"])
    fp = sum(1 for r in rows if r["label"] == "valid" and r["flagged"])
    tn = sum(1 for r in rows if r["label"] == "valid" and not r["flagged"])
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else (0.0 if precision == 0 or recall == 0 else None)
    return {"n": len(rows), "tp": tp, "fn": fn, "fp": fp, "tn": tn, "precision": precision, "recall": recall, "f1": f1,
            "false_acceptance_rate": fn / (tp + fn) if tp + fn else None,
            "false_rejection_rate": fp / (fp + tn) if fp + tn else None}


def evaluate(mode: str, repeats: int = 1, judge=None, budget=None) -> Path:
    """With a budget, stop before a case once a limit is reached; a case whose judge call was refused is dropped
    (the validator would otherwise read the refusal as 'judge error' and not flag). Partial results are saved with
    complete: false and are not reported as scores."""
    from evals.budget import BudgetExceeded
    OUT.mkdir(parents=True, exist_ok=True)
    rows, stopped = [], None
    for r in range(1, repeats + 1):
        for case in CASES:
            if budget and (stopped := budget.exhausted()):
                break
            try:
                row = run_case(case, mode, judge)
            except BudgetExceeded as exc:
                stopped = str(exc)
                break
            if any("BudgetExceeded" in str(reason) for reason in row["reasons"]):
                stopped = "budget reached during a judge call"
                break
            row["repeat"] = r
            rows.append(row)
        if stopped:
            break
    path = OUT / (f"{mode}.json" if not stopped else f"{mode}.partial.json")
    path.write_text(json.dumps({"mode": mode, "repeats": repeats, "complete": not stopped, "stopped": stopped,
                                "rows": rows, "scores": scores(rows) if not stopped else None}, indent=1))
    if stopped:
        print(f"STOPPED: {stopped}. {len(rows)} case runs saved to {path.name}; re-run for complete scores.")
    return path


def report() -> Path:
    lines = ["# Runtime validator on labelled cases", "",
             f"{len(CASES)} cases: {sum(c['label'] == 'valid' for c in CASES)} valid, "
             f"{sum(c['label'] == 'invalid' for c in CASES)} invalid (one injected defect each). Positive = invalid.", "",
             "| Mode | Runs | Precision | Recall | F1 | False acceptance | False rejection | Model calls / case |",
             "|---|---|---|---|---|---|---|---|"]
    by_defect = defaultdict(dict)
    for mode in ("deterministic", "ai", "combined"):
        path = OUT / f"{mode}.json"
        if not path.is_file():
            lines.append(f"| {mode} | pending | | | | | | |")
            continue
        data = json.loads(path.read_text())
        s = data["scores"]
        calls = sum(r["model_calls"] for r in data["rows"]) / len(data["rows"])
        lines.append(f"| {mode} | {s['n']} | {_p(s['precision'])} | {_p(s['recall'])} | {_p(s['f1'])} | "
                     f"{_p(s['false_acceptance_rate'])} | {_p(s['false_rejection_rate'])} | {calls:.2f} |")
        for r in data["rows"]:
            key = r["defect"] or f"valid ({r['expected']})"
            by_defect[key].setdefault(mode, []).append(r["flagged"])
    lines += ["", "## Flag rate by case type (invalid rows: higher is better; valid rows: lower is better)", "",
              "| Case type | Design expectation | deterministic | ai | combined |", "|---|---|---|---|---|"]
    expect = {c["defect"]: c["detectable_by"] for c in CASES if c["defect"]}
    for key in sorted(by_defect, key=lambda k: (k.startswith("valid"), k)):
        cells = [_p(sum(v) / len(v)) if (v := by_defect[key].get(m)) else "pending" for m in ("deterministic", "ai", "combined")]
        lines.append(f"| {key} | {expect.get(key, '-')} | " + " | ".join(cells) + " |")
    path = OUT / "report.md"
    path.write_text("\n".join(lines) + "\n")
    return path


def recovery(run_dir: Path, configs=("C1", "C2", "C5", "C6")) -> str:
    """End-to-end validator behaviour from saved pipeline runs (graded): revisions, recovery, cost of validation."""
    graded = {}
    for line in (run_dir / "graded.jsonl").read_text().splitlines():
        g = json.loads(line)
        graded[(g["config"], g["item_id"], g["trial"])] = g
    runs = {}
    for line in (run_dir / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        runs[(r["config"], r["item_id"], r["trial"])] = r
    out = ["| Config | Runs | Revised | Success if revised | Success if not revised | Failed at the cap | "
           "Validator tokens / run | Validator calls / run |", "|---|---|---|---|---|---|---|---|"]
    for config in configs:
        keys = [k for k in runs if k[0] == config and runs[k]["status"] == "ok" and k in graded]
        if not keys:
            continue
        revised = [k for k in keys if ((runs[k]["detail"] or {}).get("revisions") or 0) > 0]
        plain = [k for k in keys if k not in revised]
        ok = lambda ks: _p(sum(graded[k]["grade"]["success"] for k in ks) / len(ks)) if ks else "n/a"
        cap = [k for k in revised if (runs[k]["detail"].get("revisions") or 0) >= 2 and not graded[k]["grade"]["success"]]
        vt = [((runs[k]["usage"].get("by_component") or {}).get("validator") or {}) for k in keys]
        tok = [x.get("input_tokens", 0) + x.get("output_tokens", 0) for x in vt if x.get("input_tokens") is not None]
        out.append(f"| {config} | {len(keys)} | {_p(len(revised) / len(keys))} | {ok(revised)} | {ok(plain)} | {len(cap)} | "
                   f"{sum(tok) / len(tok) if tok else 0:,.0f} | {sum(x.get('calls', 0) for x in vt) / len(vt):.2f} |")
    return "\n".join(out)


def _p(v):
    return "n/a" if v is None else f"{100 * v:.1f}%"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["deterministic", "ai", "combined"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--recovery", type=Path)
    from evals.budget import add_arguments, from_args
    add_arguments(parser)
    from evals import settings
    settings.add_argument(parser)
    args = parser.parse_args()
    loop._load_env()
    settings.apply(args.reasoning_effort)  # one reasoning effort for every component, as in evals.run
    if args.mode:
        if args.mode != "deterministic" and not os.environ.get("OPENAI_API_KEY"):
            raise SystemExit("ai and combined modes call the model: set OPENAI_API_KEY")
        with from_args(args, f"validator {args.mode}").install() as budget:   # hard stop per judge call
            print(f"saved -> {evaluate(args.mode, args.repeats, budget=budget)}")
        print(budget.describe())
    if args.report or args.mode:
        print(f"report -> {report()}")
    if args.recovery:
        print(recovery(args.recovery))


if __name__ == "__main__":
    main()
