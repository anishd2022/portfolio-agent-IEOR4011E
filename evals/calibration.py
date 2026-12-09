"""Human calibration of the graders (course 11.9). No labels are ever generated here: people fill them in.

    python -m evals.calibration export evals/results/prelim --n 30     # blinded sheets for two annotators
    # each annotator fills `label` (pass / fail) in their own CSV, without seeing the other's
    python -m evals.calibration score evals/results/prelim             # agreement and kappa, written to calibration/report.md
    python -m evals.calibration score-quality evals/results/prelim     # Score 2 rubric vs humans -> calibration/quality_report.md

Export: about 30 saved answers, stratified across architectures, question types and code verdicts, shuffled, with
architecture labels stripped. The key that maps sample ids back to runs is in key.json; annotators should not open it.
The sample is split into a development half (to tune the judge prompt if needed) and a held-out half (to report).

Score: human-human agreement and Cohen's kappa; then each automatic grader against the human consensus (items where
both annotators agree; disagreements go to `adjudicated.csv` if a third pass resolves them): agreement, kappa,
precision and recall for wrong answers, false acceptance and false rejection. Trust bar: agreement > 80% and
kappa > 0.6 on the held-out half. Until then every judged number stays provisional.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

from evals import dataset
from evals.judge import blind, load_judgments
from evals.judge import _show, reference_facts

FIELDS = ["sample_id", "split", "question", "as_of", "reference_facts", "required_claims", "prohibited_claims",
          "answer", "label", "confidence", "notes"]
# Score 2 (evals/quality_judge.py): annotators also give the five rubric scores, 1-5, with the same anchors
QUALITY_FIELDS = ["q_grounding", "q_completeness", "q_reasoning", "q_relevance", "q_uncertainty"]
FIELDS = FIELDS[:-1] + QUALITY_FIELDS + FIELDS[-1:]
INSTRUCTIONS = """# Grading instructions (read before labelling)

You will grade answers from a financial question-answering system. You do not know which system wrote each answer.
Work alone; do not discuss items with the other annotator until both sheets are complete.

For each row, fill `label` with **pass** or **fail**, `confidence` with 1 (unsure) to 3 (sure), and optional `notes`.

An answer **passes** only if all of these hold:
1. It answers the question that was asked (the right company, period and measure).
2. Every figure it states matches the reference facts (allow rounding to the precision shown; a figure missing from
   the reference facts counts against it if it is presented as fact).
3. For rows with required claims: each required claim is made in substance. No prohibited claim is made.
4. If the right behaviour was to ask the user for missing information or to decline a forecast, it does that
   instead of answering.
5. Opinions are labelled as opinions; no buy/sell instruction is presented as fact.

Ignore style, length, confidence and citation formatting. A longer or more confident answer is not better.
A correct answer that discloses a data limitation (for example, a missing month of data) passes.

## Quality scores (q_ columns, 1 to 5)

Score these after `label`, independently of it, with the anchors in `quality_rubric.md`. Count each problem in one
category only: a false or unsupported statement in grounding, a missing part in completeness, a wrong inference in
reasoning, padding in relevance, a missing or wrong caveat in uncertainty. Leave a q_ cell blank if you cannot judge.
"""


def export(run_dir: Path, n: int = 30, seed: int = 11) -> Path:
    meta = json.loads((run_dir / "meta.json").read_text())
    path = Path(meta["dataset"])
    items = {i.id: i for i in dataset.load(path if path.is_absolute() else dataset.ROOT_DIR / path)}
    graded = [json.loads(l) for l in (run_dir / "graded.jsonl").read_text().splitlines()]
    graded = [g for g in graded if g["status"] == "ok"]
    rng = random.Random(seed)
    # stratify: (config, rubric or code item, code verdict); round-robin draw so every stratum appears
    strata: dict[tuple, list] = {}
    for g in graded:
        strata.setdefault((g["config"], g["grading"], g["grade"]["success"]), []).append(g)
    for v in strata.values():
        rng.shuffle(v)
    chosen, keys = [], sorted(strata, key=str)
    while len(chosen) < n and any(strata[k] for k in keys):
        for k in keys:
            if strata[k] and len(chosen) < n:
                chosen.append(strata[k].pop())
    rng.shuffle(chosen)
    out_dir = run_dir / "calibration"
    out_dir.mkdir(exist_ok=True)
    rows, key = [], {}
    for i, g in enumerate(chosen, 1):
        item = items[g["item_id"]]
        sid = f"S{i:03d}"
        rubric = item.spec.get("rubric") or {}
        # annotators see the same independent evidence as the judge (oracle values with periods, filing excerpts)
        facts = ([f.lstrip("- ").strip() for f in reference_facts(item)] if rubric
                 else [f"{e['name']}: {_show(e, item.as_of)}" for e in item.expected])
        if item.disposition != "answer":
            facts.append(f"Expected behaviour: {item.disposition} (ask for missing input / decline to forecast)")
        rows.append({"sample_id": sid, "split": "dev" if i <= len(chosen) // 2 else "holdout",
                     "question": item.question, "as_of": item.as_of, "reference_facts": " | ".join(facts),
                     "required_claims": " | ".join(rubric.get("required_claims", [])),
                     "prohibited_claims": " | ".join(rubric.get("prohibited_claims", [])),
                     "answer": blind(g["answer"]), "label": "", "confidence": "", "notes": ""})
        key[sid] = {"run_id": g["run_id"], "config": g["config"], "item_id": g["item_id"], "trial": g["trial"]}
    for annotator in ("annotator_1", "annotator_2"):
        with (out_dir / f"{annotator}.csv").open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    (out_dir / "key.json").write_text(json.dumps(key, indent=1))
    (out_dir / "instructions.md").write_text(INSTRUCTIONS)
    from evals.quality_judge import rubric_text
    (out_dir / "quality_rubric.md").write_text("# Score 2 rubric (same text the judge sees)\n\n```\n" + rubric_text() + "\n```\n")
    return out_dir


def kappa(a: list[bool], b: list[bool]) -> float | None:
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe == 1 else (po - pe) / (1 - pe)


def compare(truth: list[bool], pred: list[bool]) -> dict:
    """truth/pred: True = pass. Positive class for precision/recall = wrong answer (fail)."""
    n = len(truth)
    if not n:
        return {"n": 0}
    tp = sum(not t and not p for t, p in zip(truth, pred))   # wrong answer, grader failed it
    fn = sum(not t and p for t, p in zip(truth, pred))       # wrong answer, grader passed it: false acceptance
    fp = sum(t and not p for t, p in zip(truth, pred))       # right answer, grader failed it: false rejection
    tn = sum(t and p for t, p in zip(truth, pred))
    return {"n": n, "agreement": (tp + tn) / n, "kappa": kappa(truth, pred),
            "precision_wrong": tp / (tp + fp) if tp + fp else None, "recall_wrong": tp / (tp + fn) if tp + fn else None,
            "false_acceptance": fn / (tp + fn) if tp + fn else None, "false_rejection": fp / (fp + tn) if fp + tn else None,
            "human_pass_share": sum(truth) / n}


def _labels(path: Path) -> dict[str, bool]:
    out = {}
    with path.open() as fh:
        for row in csv.DictReader(fh):
            label = (row.get("label") or "").strip().lower()
            if label in ("pass", "fail"):
                out[row["sample_id"]] = label == "pass"
    return out


def score(run_dir: Path) -> Path:
    cal = run_dir / "calibration"
    a1, a2 = _labels(cal / "annotator_1.csv"), _labels(cal / "annotator_2.csv")
    key = json.loads((cal / "key.json").read_text())
    split = {}
    with (cal / "annotator_1.csv").open() as fh:
        split = {r["sample_id"]: r["split"] for r in csv.DictReader(fh)}
    both = sorted(set(a1) & set(a2))
    lines = ["# Human calibration", "", f"Labelled by both annotators: {len(both)} of {len(key)}."]
    if not both:
        (cal / "report.md").write_text("\n".join(lines + ["", "pending: no labels yet."]) + "\n")
        return cal / "report.md"
    hh = compare([a1[s] for s in both], [a2[s] for s in both])
    lines += ["", f"Human-human: agreement {hh['agreement']:.1%}, kappa {_f(hh['kappa'])} (n={hh['n']}).", ""]
    adjudicated = _labels(cal / "adjudicated.csv") if (cal / "adjudicated.csv").is_file() else {}
    consensus = {s: a1[s] for s in both if a1[s] == a2[s]}
    consensus.update(adjudicated)
    graded = {}
    for line in (run_dir / "graded.jsonl").read_text().splitlines():
        g = json.loads(line)
        graded[g["run_id"]] = g
    graders = {"code (deterministic)": lambda g: g["grade"]["success"]}
    for judge_id in ("J0", "J3", "J4", "J5", "J1"):
        verdicts = load_judgments(run_dir, judge_id)
        if verdicts:
            graders[f"code + {judge_id} (rubric items)"] = (lambda v: lambda g: (g["grade"]["success"] and v[g["run_id"]]["pass"])
                                                            if g["grading"] == "code+judge" and v.get(g["run_id"], {}).get("pass") is not None
                                                            else (g["grade"]["success"] if g["grading"] == "code" else None))(verdicts)
    lines += ["| Grader | Split | n | Agreement | Kappa | Precision (wrong) | Recall (wrong) | False acceptance | False rejection | Human pass share |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for name, fn in graders.items():
        for part in ("holdout", "dev", "all"):
            sids = [s for s in consensus if part == "all" or split.get(s) == part]
            pairs = [(consensus[s], fn(graded[key[s]["run_id"]])) for s in sids if key[s]["run_id"] in graded]
            pairs = [(t, p) for t, p in pairs if p is not None]
            m = compare([t for t, _ in pairs], [bool(p) for _, p in pairs])
            if m["n"]:
                lines.append(f"| {name} | {part} | {m['n']} | {m['agreement']:.1%} | {_f(m['kappa'])} | {_f(m['precision_wrong'])} | "
                             f"{_f(m['recall_wrong'])} | {_f(m['false_acceptance'])} | {_f(m['false_rejection'])} | {m['human_pass_share']:.1%} |")
    lines += ["", "Trust bar (course 11.9): agreement > 80% and kappa > 0.6 on the held-out split. When one label dominates, "
              "kappa can be low despite high agreement (the kappa paradox): read recall on wrong answers directly."]
    (cal / "report.md").write_text("\n".join(lines) + "\n")
    return cal / "report.md"


def weighted_kappa(a: list[int], b: list[int], k: int = 5) -> float | None:
    """Quadratic-weighted Cohen's kappa on 1..k ordinal scores: 1 - sum(w*O) / sum(w*E), w = (i-j)^2/(k-1)^2."""
    n = len(a)
    if n < 2:
        return None
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[x - 1][y - 1] += 1
    ra = [sum(row) for row in obs]
    cb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * obs[i][j]
            den += w * ra[i] * cb[j] / n
    return None if den == 0 else 1 - num / den


def ordinal_agreement(a: list[int], b: list[int]) -> dict:
    n = len(a)
    return {"n": n, "exact": sum(x == y for x, y in zip(a, b)) / n if n else None,
            "within_1": sum(abs(x - y) <= 1 for x, y in zip(a, b)) / n if n else None,
            "qwk": weighted_kappa(a, b), "mean_diff": sum(y - x for x, y in zip(a, b)) / n if n else None}


def _quality_labels(path: Path) -> dict[str, dict[str, int]]:
    out = {}
    with path.open() as fh:
        for row in csv.DictReader(fh):
            scores = {}
            for f in QUALITY_FIELDS:
                v = (row.get(f) or "").strip()
                if v in ("1", "2", "3", "4", "5"):
                    scores[f[2:]] = int(v)
            if scores:
                out[row["sample_id"]] = scores
    return out


def score_quality(run_dir: Path) -> Path:
    """Score 2 judge vs the human mean (rounded), per category. Trust bar: QWK >= 0.6 and within-1 >= 90% on the
    held-out split for every category; until then Score 2 is reported as provisional."""
    from evals import quality_judge
    cal = run_dir / "calibration"
    h1, h2 = _quality_labels(cal / "annotator_1.csv"), _quality_labels(cal / "annotator_2.csv")
    key = json.loads((cal / "key.json").read_text())
    with (cal / "annotator_1.csv").open() as fh:
        split = {r["sample_id"]: r["split"] for r in csv.DictReader(fh)}
    judged = quality_judge.load(run_dir)
    lines = ["# Score 2 calibration (quality rubric)", "",
             "| Category | Comparison | Split | n | Exact | Within 1 | QWK | Mean diff (2nd - 1st) |", "|---|---|---|---|---|---|---|---|"]
    verdict = {}
    for cat in quality_judge.CATEGORIES:
        for part in ("holdout", "dev"):
            sids = [s for s in key if split.get(s) == part]
            both = [s for s in sids if cat in h1.get(s, {}) and cat in h2.get(s, {})]
            hh = ordinal_agreement([h1[s][cat] for s in both], [h2[s][cat] for s in both])
            human = {s: round((h1[s][cat] + h2[s][cat]) / 2 + 1e-9) for s in both}
            pairs = [(human[s], judged[key[s]["run_id"]]["scores"][cat]) for s in both if key[s]["run_id"] in judged]
            hj = ordinal_agreement([h for h, _ in pairs], [j for _, j in pairs])
            for name, m in (("human vs human", hh), ("human mean vs judge", hj)):
                if m["n"]:
                    lines.append(f"| {cat} | {name} | {part} | {m['n']} | {m['exact']:.0%} | {m['within_1']:.0%} | "
                                 f"{_f(m['qwk'])} | {m['mean_diff']:+.2f} |")
            if part == "holdout":
                verdict[cat] = bool(hj["n"] >= 10 and (hj["qwk"] or 0) >= 0.6 and (hj["within_1"] or 0) >= 0.9)
    passed = verdict and all(verdict.values())
    lines += ["", "Trust bar: on the held-out split, every category has n >= 10, QWK >= 0.6 and within-1 >= 90%.",
              f"Result: {'PASSED - Score 2 may be reported without the provisional label' if passed else 'NOT MET - keep Score 2 provisional'}"
              + (f" (failing: {', '.join(c for c, ok in verdict.items() if not ok)})" if verdict and not passed else "") + "."]
    (cal / "quality_report.md").write_text("\n".join(lines) + "\n")
    return cal / "quality_report.md"


def _f(v):
    return "n/a" if v is None else f"{v:.2f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["export", "score", "score-quality"])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--n", type=int, default=30)
    args = parser.parse_args()
    if args.action == "export":
        print(export(args.run_dir, args.n))
    else:
        print(score(args.run_dir) if args.action == "score" else score_quality(args.run_dir))


if __name__ == "__main__":
    main()
