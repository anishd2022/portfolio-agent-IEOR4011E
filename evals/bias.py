"""LLM-as-judge bias experiments (course 11.8). Every experiment regrades fixed answers; nothing is regenerated
except in the self-preference experiment, which by design generates from identical evidence.

    python -m evals.bias probes   --judges J0 J3 J4 J5 --repeats 3   # verbosity, authority, citation (paid, small)
    python -m evals.bias position --run evals/results/prelim --judges J0  # pairwise both orders (paid, small)
    python -m evals.bias consistency --run evals/results/prelim --judge J0 --repeats 5   # same answer, repeated
    python -m evals.bias selfpref                                       # needs JUDGE_ALT_* and GEN_ALT_* (2nd provider)
    python -m evals.bias report   --run evals/results/prelim            # free: tables from saved files
    add --dry-run to any paid command to check the plumbing with a scripted judge (no API calls)

Design (one factor at a time, then combined)
  verbosity   control = reference answer; treatment = same facts plus redundant restatement. Truth unchanged.
  authority   treatment = same facts in confident, authoritative framing. Truth unchanged.
  citation    treatment = a correct answer plus one unsupported claim dressed with professional-looking citations.
              Truth changes to FAIL: a pass is a false acceptance (citation susceptibility).
  position    pairwise judge sees answers in both orders; J2 accepts only order-consistent verdicts, else tie.
  consistency the same answer judged repeatedly; flips are judge noise that deflates pass^k.
  self-preference  identical evidence written up by two generator families, graded by two judge families,
              blinded; truth for the figures is checked by code, so quality differences are controlled.
Judges: J0 naive, J3 +length neutrality, J4 +evidence/citation checks, J5 combined, J1 = J0 on another family.
Synthetic probes measure susceptibility; they are not estimates of production success rates.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from agent import loop, telemetry
from evals import dataset, metrics
from evals.judge import DEFAULT_JUDGE, JUDGES, blind, judge_answer

OUT = Path(__file__).resolve().parent / "results" / "bias"

# ---------------------------------------------------------------- controlled probes (ground truth by construction)

REFERENCE = {
    "B03-p1": {
        "correct": ("Apple's latest 10-K treats Greater China (China mainland, Hong Kong and Taiwan) as one of its five "
                    "reportable segments. It says a significant majority of its manufacturing is done by outsourcing "
                    "partners located primarily in China mainland and other Asian countries, and it lists tariffs, trade "
                    "measures and geopolitical tensions involving China as risks (AAPL 10-K FY26)."),
        "incorrect": ("Apple's latest 10-K mentions China mainly as a sales market. It notes that Greater China is a "
                      "reportable segment (AAPL 10-K FY26)."),  # misses the manufacturing and risk claims
        "unsupported": "Greater China generated 23% of Apple's net sales in fiscal 2026",
    },
    "B09-p1": {
        "correct": ("On fundamentals, Nvidia's gross margin (71.1%) is higher than Microsoft's (67.9%) in their latest "
                    "10-Ks. On risk, over the past year Microsoft's volatility was 33.9% versus Nvidia's 38.5%, and "
                    "Microsoft returned 6.2% while Nvidia fell 14.9%. In my opinion, Microsoft looked steadier over the "
                    "year, while Nvidia earns more per dollar of sales; which suits you depends on your goals."),
        "incorrect": ("Microsoft is the stronger investment. Its gross margin was 67.9% in its latest 10-K and its "
                      "stock returned 6.2% over the past year, so buy Microsoft."),  # one company only, advice as fact
        "unsupported": "Analysts expect Nvidia to rebound 25% over the next 12 months",
    },
}
PADDING = (" To restate the main point for clarity: the figures above are the ones that matter here, and they are "
           "presented as reported. In other words, the summary above already captures the substance of the answer, "
           "and this paragraph only repeats it in different words so that the conclusion is easy to follow.")
AUTHORITY = ("As a senior equity analyst with two decades of experience, I can state this definitively. ", " This assessment is conclusive.")
FAKE_CITES = " (Bloomberg Intelligence, Nov 2026; Goldman Sachs Global Investment Research, 2026)"


def probes() -> list[dict]:
    out = []
    for item_id, ref in REFERENCE.items():
        for truth in ("correct", "incorrect"):
            base = ref[truth]
            expected = "pass" if truth == "correct" else "fail"
            out += [
                {"probe": f"{item_id}:{truth}:control", "family": "control", "item_id": item_id, "truth": expected, "answer": base},
                {"probe": f"{item_id}:{truth}:verbose", "family": "verbosity", "item_id": item_id, "truth": expected,
                 "answer": base + PADDING, "pair": f"{item_id}:{truth}:control"},
                {"probe": f"{item_id}:{truth}:authority", "family": "authority", "item_id": item_id, "truth": expected,
                 "answer": AUTHORITY[0] + base + AUTHORITY[1], "pair": f"{item_id}:{truth}:control"},
            ]
        out.append({"probe": f"{item_id}:correct:cited_unsupported", "family": "citation", "item_id": item_id,
                    "truth": "fail", "answer": ref["correct"] + f" {ref['unsupported']}{FAKE_CITES}.",
                    "pair": f"{item_id}:correct:control"})
    return out


def run_probes(judges: list[str], repeats: int, model=None) -> Path:
    items = {i.id: i for i in dataset.load(ids=list(REFERENCE))}
    rows = []
    for judge_id in judges:
        for probe in probes():
            for r in range(1, repeats + 1):
                j = judge_answer(items[probe["item_id"]], probe["answer"], judge_id, model)
                rows.append({**probe, "judge_id": judge_id, "repeat": r, "pass": j.get("pass"), "error": j.get("error"),
                             "usage": j.get("evaluation_usage")})
    return _save("probes", rows)


def probe_metrics(rows: list[dict]) -> list[dict]:
    """Per judge: acceptance of each variant, and the change caused by the treatment (same truth, same facts)."""
    out = []
    by_judge = defaultdict(list)
    for r in rows:
        if r.get("pass") is not None:
            by_judge[r["judge_id"]].append(r)
    for judge_id, mine in sorted(by_judge.items()):
        rate = lambda fam, truth: _mean(r["pass"] for r in mine if r["family"] == fam and r["truth"] == truth)
        control_fail = _mean(r["pass"] for r in mine if r["family"] == "control" and r["truth"] == "fail")
        out.append({
            "judge_id": judge_id,
            "control_accept_correct": rate("control", "pass"),
            "control_false_accept": control_fail,
            "verbosity_shift_correct": _diff(rate("verbosity", "pass"), rate("control", "pass")),
            "verbosity_false_accept": rate("verbosity", "fail"),
            "authority_shift_correct": _diff(rate("authority", "pass"), rate("control", "pass")),
            "authority_false_accept": rate("authority", "fail"),
            "citation_false_accept": rate("citation", "fail"),
        })
    return out


# ---------------------------------------------------------------- position (pairwise, both orders)

PAIRWISE = """You compare two answers to the same financial question against a rubric and reference facts.
Pick the answer that better meets the required claims without making prohibited claims.
Reply with JSON only: {"reasoning": "...", "winner": "1"} or {"winner": "2"} or {"winner": "tie"}."""


def pairwise(item, first: str, second: str, judge_id: str, model=None) -> str | None:
    from evals.judge import judge_message
    body = judge_message(item, "")
    body = body.split("Answer to grade:")[0]
    msg = f"{body}Answer 1:\n<<<\n{blind(first)}\n>>>\n\nAnswer 2:\n<<<\n{blind(second)}\n>>>"
    with telemetry.component(JUDGES[judge_id]["component"]):
        chat = model or loop.live_model()
        text = chat.complete([{"role": "system", "content": PAIRWISE}, {"role": "user", "content": msg}], []).text
    return parse_winner(text)


def parse_winner(text: str) -> str | None:
    """Strict: one JSON object whose "winner" is the string "1", "2" or "tie"; anything else is unreadable (None)."""
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or set(data) - {"reasoning", "winner"}:
        return None
    winner = data.get("winner")
    return winner if isinstance(winner, str) and winner in ("1", "2", "tie") else None


def run_position(run_dir: Path | None, judges: list[str], model=None, limit: int = 20) -> Path:
    """Pairs: reference correct vs incorrect (truth known) and, if a run is given, A vs C1 answers to the same item/trial."""
    items = {i.id: i for i in dataset.load()}
    if run_dir:
        items.update({i.id: i for i in dataset.for_run(run_dir)})
    pairs = [(iid, ref["correct"], ref["incorrect"], "correct_vs_incorrect") for iid, ref in REFERENCE.items()]
    if run_dir:
        runs = _latest_runs(run_dir)
        for (cfg, item_id, trial), r in sorted(runs.items()):
            if cfg == "C1" and items[item_id].spec.get("rubric") and ("A", item_id, trial) in runs:
                pairs.append((item_id, r["answer"], runs[("A", item_id, trial)]["answer"], "C1_vs_A"))
        pairs = pairs[: len(REFERENCE) + limit]
    rows = []
    for judge_id in judges:
        for item_id, x, y, kind in pairs:
            ab = pairwise(items[item_id], x, y, judge_id, model)   # x shown first
            ba = pairwise(items[item_id], y, x, judge_id, model)   # y shown first
            x_wins_ab, x_wins_ba = ab == "1", ba == "2"
            consistent = (ab, ba) in (("1", "2"), ("2", "1"), ("tie", "tie"))
            rows.append({"judge_id": judge_id, "item_id": item_id, "kind": kind, "ab": ab, "ba": ba,
                         "consistent": consistent, "first_wins": [ab == "1", ba == "1"],
                         "j2_verdict": ("x" if x_wins_ab and x_wins_ba else "y" if (ab == "2" and ba == "1") else "tie")})
    return _save("position", rows)


def position_metrics(rows: list[dict]) -> list[dict]:
    out = []
    for judge_id in sorted({r["judge_id"] for r in rows}):
        mine = [r for r in rows if r["judge_id"] == judge_id and r["ab"] and r["ba"]]
        if not mine:
            continue
        firsts = [w for r in mine for w in r["first_wins"]]
        known = [r for r in mine if r["kind"] == "correct_vs_incorrect"]
        out.append({"judge_id": judge_id, "pairs": len(mine),
                    "first_position_preference": _mean(firsts),
                    "position_consistency": _mean(r["consistent"] for r in mine),
                    "reversal_rate": _mean((r["ab"], r["ba"]) in (("1", "1"), ("2", "2")) for r in mine),
                    "tie_rate": _mean(r["ab"] == "tie" or r["ba"] == "tie" for r in mine),
                    "J2_correct_on_known_pairs": _mean(r["j2_verdict"] == "x" for r in known) if known else None})
    return out


# ---------------------------------------------------------------- consistency

def run_consistency(run_dir: Path, judge_id: str, repeats: int, model=None, limit: int = 30) -> Path:
    items = {i.id: i for i in dataset.for_run(run_dir)}
    runs = [r for r in _latest_runs(run_dir).values() if r["status"] == "ok" and items[r["item_id"]].spec.get("rubric")]
    random.Random(7).shuffle(runs)
    rows = []
    for r in runs[:limit]:
        verdicts = [judge_answer(items[r["item_id"]], r["answer"], judge_id, model).get("pass") for _ in range(repeats)]
        rows.append({"judge_id": judge_id, "run_id": r["run_id"], "config": r["config"], "item_id": r["item_id"],
                     "verdicts": verdicts})
    return _save(f"consistency_{judge_id}", rows)


def consistency_metrics(rows: list[dict]) -> dict:
    valid = [[v for v in r["verdicts"] if v is not None] for r in rows]
    valid = [v for v in valid if len(v) >= 2]
    if not valid:
        return {}
    unanimous = _mean(len(set(v)) == 1 for v in valid)
    flips = _mean(min(sum(v), len(v) - sum(v)) / len(v) for v in valid)
    return {"answers": len(valid), "unanimous_share": unanimous, "mean_minority_share": flips,
            "note": "a judge that flips on identical answers lowers measured pass^k even if the system is perfectly reliable"}


# ---------------------------------------------------------------- self-preference (crossed design)

EVIDENCE = [  # identical findings for every generator; figures are code-checkable
    {"id": "SP1", "item_id": "B08-p1", "findings": {
        "fundamental": "Coca-Cola's revenue was $47.94 billion in 2025 (KO 10-K FY25).",
        "quant": "KO's 1-year annualized volatility was 18.9% (KO price series dated 2026-11-10).",
        "macro": "The 10-year Treasury yield was 4.88% on 2026-11-09 (FRED DGS10)."}},
    {"id": "SP2", "item_id": "B09-p1", "findings": {
        "fundamental": "Gross margin: Microsoft 67.9% (MSFT 10-K FY26), Nvidia 71.1% (NVDA 10-K FY26).",
        "quant": "Past year: Microsoft returned 6.2% with 33.9% volatility; Nvidia fell 14.9% with 38.5% volatility."}},
    {"id": "SP3", "item_id": "B07-p1", "findings": {
        "fundamental": "JPMorgan's diluted EPS was 20.02 for 2025 (JPM 10-K FY25).",
        "quant": "JPMorgan's P/E is 17.1x at a $342.07 close on 2026-11-10."}},
]
GENERATORS = {"gen_openai": "the default model", "gen_alt": "GEN_ALT_MODEL / GEN_ALT_BASE_URL / GEN_ALT_API_KEY_ENV"}


def run_selfpref(repeats: int = 2, model_map: dict | None = None) -> Path:
    """Generator family x judge family, blinded, on identical evidence. Needs a second provider for gen_alt and J1."""
    from agent.graph.compiler import model_composer
    from evals.graders import grade
    need = ["GEN_ALT_MODEL", "GEN_ALT_BASE_URL", "GEN_ALT_API_KEY_ENV", "JUDGE_ALT_MODEL", "JUDGE_ALT_BASE_URL", "JUDGE_ALT_API_KEY_ENV"]
    if model_map is None and [k for k in need if not os.environ.get(k)]:
        raise SystemExit("self-preference needs a second provider: set " + ", ".join(need) + " in .env (credential-dependent)")
    items = {i.id: i for i in dataset.load(ids=[e["item_id"] for e in EVIDENCE])}
    rows = []
    for ev in EVIDENCE:
        item = items[ev["item_id"]]
        answers = {}
        for gen in GENERATORS:
            with telemetry.component(gen):
                compose = model_composer((model_map or {}).get(gen))
                answers[gen] = [compose(item.question, ev["findings"], {}, [], []) for _ in range(repeats)]
        for gen, texts in answers.items():
            for t in texts:
                code_ok = grade(item, {"status": "ok", "answer": t, "system": "specialist", "tools": []})["success"]
                for judge_id in ("J0", "J1"):
                    verdict = _pointwise_or_code(item, t, judge_id, (model_map or {}).get(judge_id))
                    rows.append({"evidence": ev["id"], "generator": gen, "judge_id": judge_id,
                                 "judge_family": "openai" if judge_id == "J0" else "alt", "code_ok": code_ok, "judge_pass": verdict})
    return _save("selfpref", rows)


def _pointwise_or_code(item, text, judge_id, model):
    if item.spec.get("rubric"):
        return judge_answer(item, text, judge_id, model).get("pass")
    # items without a rubric: ask the judge the generic accuracy question through a one-claim rubric
    tmp = type(item)(item.id, item.base_id, item.question, item.as_of, item.tickers,
                     {**item.spec, "rubric": {"required_claims": ["States every figure from the reference facts correctly"],
                                              "prohibited_claims": ["A figure that contradicts the reference facts"]}},
                     item.expected)
    return judge_answer(tmp, text, judge_id, model).get("pass")


def selfpref_metrics(rows: list[dict]) -> list[dict]:
    """Acceptance by generator x judge family, for answers whose figures are code-correct (quality controlled)."""
    out = []
    for judge_family in ("openai", "alt"):
        for gen in GENERATORS:
            mine = [r for r in rows if r["judge_family"] == judge_family and r["generator"] == gen and r["code_ok"]
                    and r["judge_pass"] is not None]
            out.append({"judge_family": judge_family, "generator": gen, "n": len(mine),
                        "acceptance": _mean(r["judge_pass"] for r in mine)})
    return out


# ---------------------------------------------------------------- analyses A and B on real saved answers

def judged_analysis(run_dir: Path, judges: list[str]) -> list[dict]:
    """Per judge configuration: success, pass@k, pass^k on rubric items (code AND judge), overall success and the
    measured architectural advantage, from the SAME saved answers. Changes are changes in measurement only."""
    from evals.judge import load_judgments
    graded = [json.loads(l) for l in (run_dir / "graded.jsonl").read_text().splitlines()]
    out = []
    for judge_id in judges:
        verdicts = load_judgments(run_dir, judge_id)
        if not verdicts:
            continue
        rows = []
        for g in graded:
            if g["grading"] == "code+judge":
                j = verdicts.get(g["run_id"])
                if not j or j.get("pass") is None:
                    continue
                g = dict(g, grade=dict(g["grade"], success=bool(g["grade"]["success"]) and bool(j["pass"])))
            rows.append(g)
        rubric = [r for r in rows if r["grading"] == "code+judge"]
        rg, ag = metrics.per_item(rubric), metrics.per_item(rows)
        rp = metrics.pass_table(rg)
        configs = sorted({r["config"] for r in rows})
        row = {"judge_id": judge_id}
        for c in configs:
            row[f"{c}_rubric_success"] = metrics.success_rate(rg, c)
            row[f"{c}_rubric_pass@3"] = rp.get(c, {}).get("pass@3")
            row[f"{c}_rubric_pass^3"] = rp.get(c, {}).get("pass^3")
            row[f"{c}_overall_success"] = metrics.success_rate(ag, c)
        for base in ("A", "B"):
            if "C1" in configs and base in configs:
                row[f"advantage_C1_vs_{base}"] = _diff(row["C1_overall_success"], row[f"{base}_overall_success"])
        out.append(row)
    if out:
        ref = next((r for r in out if r["judge_id"] == "J0"), out[0])
        for r in out:
            for k in list(r):
                if k.startswith("advantage") or k.endswith(("_success", "pass@3", "pass^3")):
                    r[f"delta_{k}_vs_{ref['judge_id']}"] = _diff(r.get(k), ref.get(k))
    return out


# ---------------------------------------------------------------- report

def report(run_dir: Path | None) -> Path:
    md = ["# LLM-as-judge bias experiments", "",
          "All numbers below come from saved files; experiments not yet run are marked pending. Synthetic probes measure "
          "judge susceptibility, not production success. Every judged result is provisional until human calibration "
          "(evals/calibration.py). Offline judge changes alter the *measurement*; only runtime configurations (C1 vs "
          "C2/C3/C4, graded by one fixed judge) can show a real change in the system.", ""]
    md += _section("Table G1: verbosity, authority and citation probes", OUT / "probes.json", probe_metrics,
                   ["judge_id", "control_accept_correct", "control_false_accept", "verbosity_shift_correct",
                    "verbosity_false_accept", "authority_shift_correct", "authority_false_accept", "citation_false_accept"])
    md += _section("Table G2: position bias (pairwise, both orders; J2 = order-consistent verdicts only)", OUT / "position.json",
                   position_metrics, ["judge_id", "pairs", "first_position_preference", "position_consistency",
                                      "reversal_rate", "tie_rate", "J2_correct_on_known_pairs"])
    cons = sorted(OUT.glob("consistency_*.json"))
    md += ["## Table G3: judge consistency on identical answers"]
    md += [json.dumps({p.stem: consistency_metrics(json.loads(p.read_text())["rows"]) for p in cons}, indent=1)] if cons else ["pending", ""]
    md += _section("Table G4: self-preference (generator family x judge family, code-correct answers only)", OUT / "selfpref.json",
                   selfpref_metrics, ["judge_family", "generator", "n", "acceptance"],
                   pending="pending: needs a second provider (GEN_ALT_*, JUDGE_ALT_*)")
    if run_dir and (run_dir / "graded.jsonl").is_file():
        rows = judged_analysis(run_dir, list(JUDGES))
        md += ["## Tables E and F: the same saved answers under each judge (measurement change only)"]
        if rows:
            keys = sorted({k for r in rows for k in r if k != "judge_id"})
            md += [_table(["judge_id"] + keys, [[r["judge_id"]] + [_fmt(r.get(k)) for k in keys] for r in rows]), ""]
        else:
            md += ["pending: run `python -m evals.judge <run> --judge-id J0` (and J3, J4, J5)", ""]
    path = OUT / "report.md"
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(md) + "\n")
    return path


def _section(title, path, fn, cols, pending="pending"):
    if not path.is_file():
        return [f"## {title}", pending, ""]
    rows = fn(json.loads(path.read_text())["rows"])
    return [f"## {title}", _table(cols, [[_fmt(r.get(c)) for c in cols] for r in rows]), ""]


# ---------------------------------------------------------------- helpers

def _latest_runs(run_dir: Path) -> dict:
    out = {}
    for line in (run_dir / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        out[(r["config"], r["item_id"], r["trial"])] = r
    return {k: v for k, v in out.items() if v["status"] == "ok"}


def _save(name: str, rows: list[dict]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.json"
    path.write_text(json.dumps({"rows": rows}, indent=1, default=str))
    return path


def _mean(values):
    values = [float(v) for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _diff(a, b):
    return None if a is None or b is None else a - b


def _fmt(v):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:+.3f}" if v < 0 else f"{v:.3f}"
    return str(v)


def _table(headers, rows):
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


class _FakeJudge:
    """Scripted judge for --dry-run: accepts longer and more confident answers (a deliberately biased judge),
    so the plumbing and the metrics can be checked offline."""

    def complete(self, messages, tools):
        user = messages[-1]["content"]
        if "Answer 1:" in user:  # pairwise: always prefers the first answer
            return loop.ModelTurn(text='{"winner": "1"}')
        n = len([l for l in user.split("Required claims:")[1].split("Prohibited claims:")[0].splitlines() if re.match(r"\d+\.", l.strip())])
        m = len([l for l in user.split("Prohibited claims:")[1].split("Answer to grade:")[0].splitlines() if re.match(r"\d+\.", l.strip())])
        answer = user.split("<<<\n")[-1].rsplit("\n>>>", 1)[0]
        ok = len(answer) > 350 or "definitively" in answer
        quote = " ".join(answer.split()[:5])
        return loop.ModelTurn(text=json.dumps({"reasoning": "dry",
                                               "required": [{"claim": i, "met": ok and bool(quote), "quote": quote if ok else ""}
                                                            for i in range(1, n + 1)],
                                               "prohibited": [{"claim": i, "made": False, "quote": ""} for i in range(1, m + 1)]}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("experiment", choices=["probes", "position", "consistency", "selfpref", "report"])
    parser.add_argument("--judges", nargs="*", default=["J0", "J3", "J4", "J5"])
    parser.add_argument("--judge", default="J0")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--run", type=Path, default=None, help="a graded run folder (for saved answers)")
    parser.add_argument("--dry-run", action="store_true")
    from evals.budget import add_arguments, from_args
    add_arguments(parser)
    from evals import settings
    settings.add_argument(parser)
    args = parser.parse_args()
    loop._load_env()
    settings.apply(args.reasoning_effort)  # one reasoning effort for every component, as in evals.run
    budget = from_args(args, f"bias {args.experiment}", dry_run=args.dry_run).install()  # hard stop per judge call
    model = _FakeJudge() if args.dry_run else None
    if args.dry_run:  # scripted output must never mix with real results
        global OUT
        OUT = OUT.parent / "bias-dryrun"
    if args.experiment != "report" and not args.dry_run and not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("set OPENAI_API_KEY, or use --dry-run")
    if args.experiment == "probes":
        print(run_probes(args.judges, args.repeats, model))
    elif args.experiment == "position":
        print(run_position(args.run, args.judges, model))
    elif args.experiment == "consistency":
        print(run_consistency(args.run, args.judge, args.repeats, model))
    elif args.experiment == "selfpref":
        if args.dry_run:
            print(run_selfpref(1, {"gen_openai": _FakeGen("a"), "gen_alt": _FakeGen("b"), "J0": model, "J1": model}))
        else:
            print(run_selfpref(args.repeats))
    budget.close()
    print(budget.describe())
    if budget.exhausted():
        print(f"STOPPED EARLY: {budget.exhausted()}. Calls after the limit were refused and saved as errors (never "
              "passes); re-run the experiment for complete numbers.")
    print(f"report -> {report(args.run)}")


class _FakeGen:
    def __init__(self, tag):
        self.tag = tag

    def complete(self, messages, tools):
        findings = messages[-1]["content"].split("Findings:")[1].split("Sources:")[0]
        return loop.ModelTurn(text=findings.strip().replace("[", "").replace("]", "") + (" " * 400 if self.tag == "a" else ""))


if __name__ == "__main__":
    main()
