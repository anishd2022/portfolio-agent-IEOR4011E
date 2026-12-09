"""Round 2 report for the question bank: success by configuration, category, source and agent, with 95% intervals,
paired comparisons between configurations, failure types and cost. Reads saved results only (free).

    python -m evals.bank_report evals/results/r2-main evals/results/r2-specialists --out evals/results/r2-report

Each folder must have been graded (`python -m evals.grade <folder>`). Folders may hold different configurations;
a configuration that appears in two folders is pooled. Intervals:
  - one configuration: Wilson score interval on the share of successful runs
  - two configurations on the same items: paired difference with a bootstrap interval that resamples items, and an
    exact McNemar test on the items where exactly one of them succeeded
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import random
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
BANK = ROOT / "dataset_v3_bank.yaml"
ORDER = ["S", "A", "A2", "B", "C5", "C2R1", "C2", "C1", "C6"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value from the discordant counts."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def load(folders: list[Path]) -> list[dict]:
    specs = {b["base_id"]: b for b in yaml.safe_load(BANK.read_text())["questions"]}
    rows = []
    for folder in folders:
        for line in (folder / "graded.jsonl").read_text().splitlines():
            r = json.loads(line)
            spec = specs.get(r["base_id"], {})
            r["source"] = spec.get("source", "?")
            r["category"] = spec.get("category", r.get("category"))
            r["owner"] = spec.get("agent") or ("multi" if len((spec.get("trajectory") or {}).get("required_agents") or []) > 1
                                               else "none")
            r["ok"] = bool((r.get("grade") or {}).get("success"))
            rows.append(r)
    return rows


def pct(x: float) -> str:
    return "n/a" if x != x else f"{100 * x:.1f}%"


def table_success(rows, key: str | None, configs: list[str]) -> list[str]:
    groups = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        groups[r[key] if key else "all"][r["config"]].append(r["ok"])
    head = "| " + (key or "") + " | " + " | ".join(configs) + " |"
    out = [head, "|" + "---|" * (len(configs) + 1)]
    for g in sorted(groups, key=lambda g: -sum(len(v) for v in groups[g].values())):
        cells = []
        for c in configs:
            v = groups[g].get(c, [])
            if not v:
                cells.append("")
                continue
            lo, hi = wilson(sum(v), len(v))
            cells.append(f"{pct(sum(v) / len(v))} [{pct(lo)}–{pct(hi)}] n={len(v)}")
        out.append(f"| {g} | " + " | ".join(cells) + " |")
    return out


def paired(rows, a: str, b: str, seed: int = 7, draws: int = 4000) -> dict | None:
    by = collections.defaultdict(dict)
    for r in rows:
        if r["config"] in (a, b):
            by[r["item_id"]].setdefault(r["config"], []).append(r["ok"])
    items = [(sum(v[a]) / len(v[a]), sum(v[b]) / len(v[b])) for v in by.values() if a in v and b in v]
    if not items:
        return None
    diff = sum(y - x for x, y in items) / len(items)
    rng = random.Random(seed)
    boots = sorted(sum(y - x for x, y in (rng.choice(items) for _ in items)) / len(items) for _ in range(draws))
    only_a = sum(1 for x, y in items if x > y)
    only_b = sum(1 for x, y in items if y > x)
    return {"pair": f"{b} − {a}", "items": len(items), "success_a": sum(x for x, _ in items) / len(items),
            "success_b": sum(y for _, y in items) / len(items), "difference": diff,
            "ci": (boots[int(0.025 * draws)], boots[int(0.975 * draws)]), "only_a": only_a, "only_b": only_b,
            "mcnemar_p": mcnemar_p(only_a, only_b)}


def pass_k(rows, config: str) -> dict | None:
    by = collections.defaultdict(list)
    for r in rows:
        if r["config"] == config:
            by[r["item_id"]].append(r["ok"])
    multi = {k: v for k, v in by.items() if len(v) > 1}
    if not multi:
        return None
    k = min(len(v) for v in multi.values())
    return {"items": len(multi), "k": k, "pass@k": sum(any(v[:k]) for v in multi.values()) / len(multi),
            "pass^k": sum(all(v[:k]) for v in multi.values()) / len(multi),
            "pass@1": sum(v[0] for v in multi.values()) / len(multi)}


def cost(rows, config: str) -> dict:
    mine = [r for r in rows if r["config"] == config]
    usage = [(r.get("usage_all_attempts") or r.get("usage") or {}) for r in mine]
    tokens = [u.get("total_tokens") or 0 for u in usage]
    dollars = [u.get("cost_usd") for u in usage]
    secs = sorted(r.get("seconds_all_attempts") or r.get("seconds") or 0 for r in mine)
    known = all(d is not None for d in dollars) and dollars
    ok = sum(r["ok"] for r in mine)
    return {"runs": len(mine), "tokens_per_run": sum(tokens) / max(1, len(mine)),
            "cost_total": sum(dollars) if known else None,
            "cost_per_success": (sum(dollars) / ok) if known and ok else None,
            "latency_mean": sum(secs) / max(1, len(secs)), "latency_p95": secs[int(0.95 * (len(secs) - 1))] if secs else None,
            "model_calls_per_run": sum(u.get("model_calls") or 0 for u in usage) / max(1, len(mine))}


def failures(rows, config: str) -> collections.Counter:
    c = collections.Counter()
    for r in rows:
        if r["config"] != config or r["ok"]:
            continue
        g = r.get("grade") or {}
        t = g.get("trajectory") or {}
        reason = g.get("failure") or "other"
        if t.get("applicable") and r.get("disposition") == "answer":
            if t.get("routing_recall") is not None and t["routing_recall"] < 1:
                reason = "routing: a needed agent was not called"
            elif t.get("required_tools_ok") is False:
                reason = "wrong or missing tool"
            elif t.get("tool_args_ok") is False:
                reason = "wrong tool arguments"
        c[reason] += 1
    return c


def table_provenance(rows, configs: list[str]) -> tuple[list[str], dict]:
    """Score 3 (evals/provenance.py). A has no evidence: its untraced numbers are 'unverifiable', not unsupported."""
    md = ["## Score 3: number provenance", "",
          "Numerical claims exclude contextual and user-provided numbers. Unsupported = not retrieved, not one step "
          "derived and not equal to an oracle value, in a run that had evidence. For A (no tools) the same numbers "
          "are unverifiable: provenance cannot be checked, which is not the same as wrong; 'Contradicts reference' "
          "is the factual-error view from Score 1.", "",
          "| Config | Answers | Numerical claims | Retrieved | Derived | Oracle-only | Unsupported | Unsupported per "
          "claim | Answers with >=1 unsupported | Unverifiable (no evidence) | Contradicts reference | Evidence source |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    out = {}
    for c in configs:
        mine = [r["provenance"] for r in rows if r["config"] == c and r.get("provenance")]
        if not mine:
            continue
        claims = sum(p["numerical_claims"] for p in mine)
        k = {key: sum(p["counts"][key] for p in mine) for key in ("retrieved", "derived", "reference_supported",
                                                                   "unsupported", "unverifiable")}
        with_unsup = sum(1 for p in mine if p["unsupported"])
        contra = sum(p["contradicts_reference"] for p in mine)
        sources = sorted({p.get("evidence_source", "?") for p in mine})
        out[c] = {"answers": len(mine), "claims": claims, **k, "contradicts_reference": contra,
                  "unsupported_rate": k["unsupported"] / claims if claims else None,
                  "answers_with_unsupported": with_unsup / len(mine), "evidence_source": sources}
        no_evidence = k["unverifiable"] and not (k["retrieved"] or k["unsupported"])
        rate = "n/a" if not claims or no_evidence else pct(k["unsupported"] / claims)
        share = "n/a" if no_evidence else pct(with_unsup / len(mine))
        md.append(f"| {c} | {len(mine)} | {claims} | {k['retrieved']} | {k['derived']} | {k['reference_supported']} | "
                  f"{k['unsupported']} | {rate} | {share} | {k['unverifiable']} | {contra} | "
                  f"{'; '.join(sources)} |")
    return md + [""], out


def table_quality(rows, configs: list[str]) -> tuple[list[str], dict]:
    """Score 2 (evals/quality_judge.py), reported beside Score 1, never combined with it."""
    from evals.quality_judge import CATEGORIES
    scored = [r for r in rows if r.get("quality") and r["quality"].get("scores")]
    if not scored:
        return [], {}
    provisional = any(r["quality"].get("provisional", True) for r in scored)
    md = ["## Score 2: answer quality (1-5 rubric)" + (" - PROVISIONAL, not yet calibrated against humans"
                                                         if provisional else ""), "",
          "Composite = weighted mean (grounding 0.30, completeness 0.25, reasoning 0.20, relevance 0.10, "
          "uncertainty 0.15). 'Among Score 1 passes' restricts to factually correct answers, so a fluent wrong answer "
          "cannot raise it.", "",
          "| Config | Scored | Composite (all) | Composite (Score 1 passes) | " + " | ".join(CATEGORIES) + " |",
          "|---|---|---|---|" + "---|" * len(CATEGORIES)]
    out = {}
    for c in configs:
        mine = [r for r in scored if r["config"] == c]
        if not mine:
            continue
        mean = lambda xs: sum(xs) / len(xs) if xs else None
        allc = mean([r["quality"]["composite"] for r in mine])
        okc = mean([r["quality"]["composite"] for r in mine if r["ok"]])
        cats = {k: mean([r["quality"]["scores"][k] for r in mine]) for k in CATEGORIES}
        out[c] = {"scored": len(mine), "composite": allc, "composite_score1_pass": okc, **cats,
                  "provisional": provisional}
        fmt = lambda v: "n/a" if v is None else f"{v:.2f}"
        md.append(f"| {c} | {len(mine)} | {fmt(allc)} | {fmt(okc)} | " + " | ".join(fmt(cats[k]) for k in CATEGORIES) + " |")
    return md + [""], out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = [r for r in load(args.folders) if r.get("grading") != "code+judge"]  # judged items reported elsewhere
    configs = [c for c in ORDER if any(r["config"] == c for r in rows)] + sorted(
        {r["config"] for r in rows} - set(ORDER))
    args.out.mkdir(parents=True, exist_ok=True)
    md = ["# Round 2 question bank: results", "",
          f"Folders: {', '.join(str(f) for f in args.folders)}. Runs: {len(rows)} (code-graded items only). "
          "Success = the deterministic task-success label; intervals are Wilson 95%.", ""]
    md += ["## Overall", ""] + table_success(rows, None, configs) + [""]
    for key, title in (("disposition", "By expected behaviour"), ("category", "By category"),
                       ("source", "By source"), ("owner", "By owning agent (single-domain items)"),
                       ("complexity", "By complexity")):
        md += [f"## {title}", ""] + table_success(rows, key, configs) + [""]
    raw = [r for r in rows if r.get("grade_raw") is not None]
    if raw:  # configs with the number filter (B): filtered answer (the config's result) vs the raw answer
        md += ["## Number filter: filtered vs raw answer (same runs)", "",
               "| Config | Runs | Filtered success | Raw success | Runs with a dropped sentence |", "|---|---|---|---|---|"]
        for c in configs:
            mine = [r for r in raw if r["config"] == c]
            if mine:
                ok_raw = sum(bool(r["grade_raw"].get("success")) for r in mine)
                dropped = sum(1 for r in mine if (r.get("number_filter") or {}).get("dropped"))
                md.append(f"| {c} | {len(mine)} | {pct(sum(r['ok'] for r in mine) / len(mine))} | "
                          f"{pct(ok_raw / len(mine))} | {dropped} |")
        md.append("")
    prov_md, prov = table_provenance(rows, configs)
    qual_md, qual = table_quality(rows, configs)
    md += prov_md + qual_md
    pairs = [(a, b) for a, b in (("B", "C5"), ("B", "C1"), ("C5", "C1"), ("A", "B"), ("S", "C5"), ("S", "B"))
             if a in configs and b in configs]
    summary = {"configs": {}, "pairs": [], "failures": {}, "pass_k": {}}
    if pairs:
        md += ["## Paired comparisons (same items)", "",
               "| Pair | Items | First | Second | Difference [95% CI] | Only first right | Only second right | McNemar p |",
               "|---|---|---|---|---|---|---|---|"]
        for a, b in pairs:
            p = paired(rows, a, b)
            if p:
                summary["pairs"].append(p)
                md.append(f"| {p['pair']} | {p['items']} | {pct(p['success_a'])} | {pct(p['success_b'])} | "
                          f"{100 * p['difference']:+.1f} pts [{100 * p['ci'][0]:+.1f}, {100 * p['ci'][1]:+.1f}] | "
                          f"{p['only_a']} | {p['only_b']} | {p['mcnemar_p']:.3g} |")
        md.append("")
    md += ["## Cost and latency (all attempts)", "",
           "| Config | Runs | Tokens/run | Model calls/run | Cost total ($) | Cost per success ($) | Latency mean (s) | p95 (s) |",
           "|---|---|---|---|---|---|---|---|"]
    for c in configs:
        k = cost(rows, c)
        summary["configs"][c] = k
        md.append(f"| {c} | {k['runs']} | {k['tokens_per_run']:,.0f} | {k['model_calls_per_run']:.1f} | "
                  f"{'n/a' if k['cost_total'] is None else f'{k['cost_total']:.2f}'} | "
                  f"{'n/a' if k['cost_per_success'] is None else f'{k['cost_per_success']:.4f}'} | "
                  f"{k['latency_mean']:.1f} | {k['latency_p95'] or 0:.1f} |")
    md += ["", "## Consistency (items run more than once)", "", "| Config | Items | k | pass@1 | pass@k | pass^k |",
           "|---|---|---|---|---|---|"]
    for c in configs:
        pk = pass_k(rows, c)
        if pk:
            summary["pass_k"][c] = pk
            md.append(f"| {c} | {pk['items']} | {pk['k']} | {pct(pk['pass@1'])} | {pct(pk['pass@k'])} | {pct(pk['pass^k'])} |")
    md += ["", "## Why runs failed", ""]
    for c in configs:
        f = failures(rows, c)
        summary["failures"][c] = dict(f)
        md.append(f"- **{c}**: " + ", ".join(f"{k} {v}" for k, v in f.most_common()) if f else f"- **{c}**: none")
    for c in configs:
        mine = [r for r in rows if r["config"] == c]
        summary["configs"][c].update(success=sum(r["ok"] for r in mine) / max(1, len(mine)),
                                     ci=wilson(sum(r["ok"] for r in mine), len(mine)))
    by_cat = collections.defaultdict(dict)
    for c in configs:
        for cat in {r["category"] for r in rows}:
            v = [r["ok"] for r in rows if r["config"] == c and r["category"] == cat]
            if v:
                by_cat[cat][c] = {"n": len(v), "success": sum(v) / len(v), "ci": wilson(sum(v), len(v))}
    summary["by_category"] = by_cat
    summary["score3_provenance"], summary["score2_quality"] = prov, qual
    (args.out / "report.md").write_text("\n".join(md) + "\n")
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print("\n".join(md))


if __name__ == "__main__":
    main()
