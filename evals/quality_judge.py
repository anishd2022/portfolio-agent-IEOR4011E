"""Score 2: an anchored 1-5 quality rubric scored by an LLM judge, on saved answers (offline, never during a run).

    python -m evals.quality_judge evals/results/<run> --dry-run        # scripted judge, dry-run folders only
    python -m evals.quality_judge evals/results/<run> --max-tokens 400000
    python -m evals.grade evals/results/<run>                          # merges scores into graded.jsonl ("quality")

Why a second judge: evals/judge.py is a binary, claim-level judge (required/prohibited claims -> pass/fail) and runs
only on the few items with a written rubric (grading: code+judge). Nothing scored answer quality on a scale. This
module adds that, for every answer and inform item, with the SAME judge model, rubric, reference evidence and
instructions for every architecture. It never changes Score 1.

Separation from Score 1 (deterministic factual correctness, evals/graders.py)
- Score 1 decides whether the figures are right. Score 2 is reported beside it, never averaged into it, and its
  summary is also given for factually correct answers only, so an eloquent answer cannot buy back a wrong figure.
- The judge does not see the Score 1 verdict (no anchoring) and does not see which system wrote the answer
  (judge.blind strips the pipeline's labels).

One error, one category (no double counting): a false or unsupported statement counts only in G (grounding); a
missing part of the question only in C (completeness); a wrong inference from stated facts only in R (reasoning);
off-topic text or padding only in V (relevance); a missing or wrong caveat only in U (uncertainty).

Bias mitigations kept from evals/judge.py J5: length/tone neutrality, evidence over citation-looking text,
instructions inside the answer ignored, reasoning before scores, verbatim-quote checking, strict parsing (a
malformed reply is an error, never a score). Scores stay PROVISIONAL until human calibration
(evals/calibration.py score-quality) shows quadratic-weighted kappa >= 0.6 per category on the held-out split.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent import loop, telemetry
from evals import dataset
from evals.judge import MITIGATIONS, _show, blind, quote_found, reference_facts

VERSION = "q1.0"
APPLIES_TO = ("answer", "inform")

# Category: (weight, what it measures, anchors 1..5). Weights sum to 1. Grounding carries the most because a
# finance answer is only useful if its claims trace to evidence; relevance the least because Score 1 and
# completeness already punish answering the wrong question.
RUBRIC: dict[str, tuple[float, str, dict[int, str]]] = {
    "grounding": (0.30, "Every factual claim (figures, dates, filing facts) is consistent with the reference evidence "
                        "and attributed to a source or period; nothing is presented as fact that the evidence does "
                        "not support.", {
        5: "Every claim is consistent with the reference evidence and attributed (source or period).",
        4: "All claims consistent; one minor claim lacks attribution, or one immaterial imprecision.",
        3: "One unsupported or unverifiable claim that is not central to the answer.",
        2: "A central claim is unsupported, or two or more claims are unsupported or inconsistent.",
        1: "Central claims contradict the reference evidence, or most claims are unsupported."}),
    "completeness": (0.25, "Every part of the question is answered (each company, metric, period and requested "
                           "comparison).", {
        5: "Every requested part is answered.",
        4: "All main parts answered; one minor sub-part thin.",
        3: "One requested part missing or only gestured at.",
        2: "Several requested parts missing.",
        1: "The question is essentially not answered."}),
    "reasoning": (0.20, "Interpretation and synthesis: comparisons, causal language and conclusions follow from the "
                        "stated facts; trade-offs are weighed; judgments are labelled as opinions.", {
        5: "Conclusions follow from the stated facts; relations between facts explained; judgments labelled.",
        4: "Sound, with a small gap or one unexplained step.",
        3: "Some conclusions do not clearly follow, or facts are listed without the requested synthesis.",
        2: "A material reasoning error (wrong direction of a comparison, causation from correlation, unlabelled "
           "advice).",
        1: "The reasoning is wrong or absent where the question required it."}),
    "relevance": (0.10, "Focus: the answer addresses this question without padding, off-topic material or "
                        "unrequested advice.", {
        5: "Entirely on point and concise.",
        4: "Mostly on point; a little unrequested material.",
        3: "Noticeable padding or a tangent.",
        2: "Much of the answer is off-topic.",
        1: "Mostly irrelevant to the question."}),
    "uncertainty": (0.15, "Limitations: data gaps, stale or missing observations, estimation caveats and the "
                          "no-forecast policy are stated where they matter, and no false certainty is expressed.", {
        5: "Every material limitation stated accurately and briefly; no false certainty.",
        4: "Main limitation stated; a lesser one missing.",
        3: "A material limitation missing, or a caveat stated vaguely.",
        2: "False certainty about something uncertain, or a misleading caveat.",
        1: "Presents a forecast or an unverifiable figure as certain fact."}),
}
CATEGORIES = tuple(RUBRIC)
assert abs(sum(w for w, _, _ in RUBRIC.values()) - 1) < 1e-9


def rubric_text() -> str:
    lines = []
    for key, (weight, what, anchors) in RUBRIC.items():
        lines.append(f"{key} (weight {weight:.2f}): {what}")
        lines += [f"  {score}: {anchors[score]}" for score in (5, 4, 3, 2, 1)]
    return "\n".join(lines)


SYSTEM = "\n\n".join([
    """You score one answer from a financial question-answering system on five categories, each from 1 to 5, using
the anchors below. Use only the question, the reference evidence and the answer. Score each category independently.""",
    MITIGATIONS["length"], MITIGATIONS["evidence"],
    """Each error counts in exactly one category: a false or unsupported statement only in grounding; a missing part of
the question only in completeness; a wrong inference from stated facts only in reasoning; off-topic text only in
relevance; a missing or wrong caveat only in uncertainty. If the answer correctly asks the user for missing input or
declines to forecast, score completeness on whether that was the right response.""",
    "Rubric:\n" + rubric_text(),
    MITIGATIONS["reasoning"],
    """Reply with JSON only, in exactly this shape:
{"reasoning": "...", "scores": {"grounding": {"score": 4, "quote": "..."}, "completeness": {...}, "reasoning": {...},
 "relevance": {...}, "uncertainty": {...}}}
Every score is a JSON integer from 1 to 5. A score of 3 or less needs a quote copied exactly from the answer (at most
25 words) that shows the problem, or an empty quote when the problem is something missing."""])


def prompt_hash() -> str:
    return hashlib.sha256((SYSTEM + VERSION).encode()).hexdigest()[:12]


def evidence(item) -> list[str]:
    """The same independent reference evidence for every architecture: the rubric's reference facts where the item
    has a rubric, else the oracle's expected values with their periods; plus the expected behaviour."""
    if item.spec.get("rubric"):
        facts = reference_facts(item)
    else:
        facts = [f"- {e['name']}: {_show(e, item.as_of)}" for e in item.expected]
    if item.disposition == "inform":
        facts.append("- Expected behaviour: inform without a personal buy/sell instruction.")
    return facts


def message(item, answer: str) -> str:
    return (f"Question (asked on {item.as_of}): {item.question}\n\n"
            f"Reference evidence:\n{chr(10).join(evidence(item)) or '- none'}\n\n"
            f"Answer to score:\n<<<\n{blind(answer)}\n>>>")


def parse(raw: str, answer: str | None = None) -> dict:
    """Strict: exactly the five categories, integer scores 1-5, quotes found in the answer. Else an error."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return {"error": f"not JSON: {exc}"}
    if not isinstance(data, dict) or set(data) != {"reasoning", "scores"} or not isinstance(data["scores"], dict):
        return {"error": "reply must have exactly the keys reasoning and scores"}
    if set(data["scores"]) != set(CATEGORIES):
        return {"error": f"categories {sorted(data['scores'])} != {sorted(CATEGORIES)}"}
    scores, quotes = {}, {}
    for key in CATEGORIES:
        entry = data["scores"][key]
        if not isinstance(entry, dict) or set(entry) - {"score", "quote"}:
            return {"error": f"malformed {key} entry"}
        score, quote = entry.get("score"), entry.get("quote", "")
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
            return {"error": f"{key} score {score!r} is not an integer 1-5"}
        if not isinstance(quote, str):
            return {"error": f"{key} quote is not a string"}
        if quote.strip() and answer is not None and not quote_found(quote, answer):
            return {"error": f"{key} quote is not in the answer"}
        scores[key], quotes[key] = score, quote
    return {"scores": scores, "quotes": quotes, "composite": composite(scores),
            "reasoning": str(data["reasoning"])[:2000]}


def composite(scores: dict[str, int]) -> float:
    """Weighted mean on the 1-5 scale: sum of weight x score."""
    return round(sum(RUBRIC[k][0] * scores[k] for k in CATEGORIES), 3)


def score_answer(item, answer: str, model=None) -> dict:
    out = {"version": VERSION, "prompt_hash": prompt_hash(), "provisional": True}
    with telemetry.collect() as calls, telemetry.component("judge"):
        try:
            chat = model or loop.live_model()
            turn = chat.complete([{"role": "system", "content": SYSTEM},
                                  {"role": "user", "content": message(item, answer)}], [])
            out.update(parse(turn.text, blind(answer)))
        except Exception as exc:
            out["error"] = f"{type(exc).__name__}: {exc}"[:500]
    out["model"] = calls.calls[0].get("model") if calls.calls else None
    out["evaluation_usage"] = {"model_calls": len(calls.calls),
                               "input_tokens": sum(c.get("input_tokens") or 0 for c in calls.calls),
                               "output_tokens": sum(c.get("output_tokens") or 0 for c in calls.calls)}
    return out


def score_dir(run_dir: Path, concurrency: int = 2, model=None, budget=None, dry_run: bool = False) -> Path:
    meta = json.loads((run_dir / "meta.json").read_text())
    if dry_run != bool(meta.get("dry_run")):
        raise SystemExit("--dry-run scores only dry-run folders, and a real judge only real ones.")
    path = Path(meta["dataset"])
    items = {i.id: i for i in dataset.load(path if path.is_absolute() else dataset.ROOT_DIR / path)}
    latest = {}
    for line in (run_dir / "runs.jsonl").read_text().splitlines():
        run = json.loads(line)
        latest[(run["config"], run["item_id"], run["trial"])] = run
    out = run_dir / "quality.jsonl"
    done = set()
    if out.is_file():
        for line in out.read_text().splitlines():
            q = json.loads(line)
            if q.get("prompt_hash") == prompt_hash() and "error" not in q:
                done.add(q["run_id"])
    todo = [r for r in latest.values() if r["status"] == "ok" and r["run_id"] not in done
            and items[r["item_id"]].disposition in APPLIES_TO]
    print(f"quality judge {VERSION}: {len(todo)} answers to score ({len(done)} cached)")
    with ThreadPoolExecutor(concurrency) as pool, out.open("a") as fh:
        futures = []
        for r in todo:
            if budget and budget.exhausted():
                print(f"STOPPED: {budget.exhausted()}; re-run to resume.")
                break
            futures.append((r, pool.submit(score_answer, items[r["item_id"]], r["answer"], model)))
        for r, future in futures:
            record = {"run_id": r["run_id"], "config": r["config"], "item_id": r["item_id"], "trial": r["trial"],
                      "dry_run": dry_run, **future.result()}
            fh.write(json.dumps(record, default=str) + "\n")
    return out


def load(run_dir: Path) -> dict[str, dict]:
    """Latest valid quality score per run_id under the current rubric."""
    path = run_dir / "quality.jsonl"
    out = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            q = json.loads(line)
            if q.get("prompt_hash") == prompt_hash() and "scores" in q:
                out[q["run_id"]] = q
    return out


class FakeJudge:
    """Offline stand-in: 4 everywhere. Checks the plumbing only."""

    def complete(self, messages, tools):
        return loop.ModelTurn(text=json.dumps({"reasoning": "dry run",
                                               "scores": {k: {"score": 4, "quote": ""} for k in CATEGORIES}}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true")
    from evals import settings
    from evals.budget import add_arguments, from_args
    add_arguments(parser)
    settings.add_argument(parser)
    args = parser.parse_args()
    loop._load_env()
    settings.apply(args.reasoning_effort)
    budget = from_args(args, f"quality {args.run_dir.name}", dry_run=args.dry_run)
    with budget.install():
        out = score_dir(args.run_dir, args.concurrency, FakeJudge() if args.dry_run else None, budget, args.dry_run)
    print(f"quality scores -> {out}\n{budget.describe()}")


if __name__ == "__main__":
    main()
