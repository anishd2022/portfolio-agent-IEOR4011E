"""Tables and plots from graded runs. Anything not yet run is written as pending, never filled in.

    python -m evals.report evals/results/<run>     -> <run>/report.md, <run>/tables/*.csv, <run>/plots/*.png
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from evals import metrics
from evals.configs import ABLATION_PAIRS, CONFIGS
from evals.grade import load_superseded

COMPLEXITY_ORDER = ["simple_fact", "single_domain_calc", "qualitative", "multi_domain_independent",
                    "multi_domain_dependent", "multi_domain_synthesis", "ambiguous_or_unsupported"]
PENDING = ["E (offline judge bias impact)", "F (bias effect on architectural advantage)", "G (bias-specific metrics)",
           "H (runtime validator impact on the validator test set)", "Human-judge calibration (kappa, agreement)"]


def _fmt(v, pct=False, digits=3):
    if v is None:
        return "n/a"
    if isinstance(v, str):
        return v
    return f"{100 * v:.1f}%" if pct else f"{v:.{digits}g}" if abs(v) < 1000 else f"{v:,.0f}"


def _table(headers, rows) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def build(run_dir: Path) -> Path:
    rows = [json.loads(l) for l in (run_dir / "graded.jsonl").read_text().splitlines()]
    meta = json.loads((run_dir / "meta.json").read_text())
    superseded = load_superseded(run_dir)
    configs = [c for c in CONFIGS if any(r["config"] == c for r in rows)]
    code_rows = [r for r in rows if r["grading"] == "code"]
    groups = metrics.per_item(code_rows)                       # conditional: operational runs only
    e2e_groups = metrics.per_item(code_rows, end_to_end=True)  # end-to-end: infrastructure failures count
    strict_groups = metrics.per_item(code_rows, field="strict_success")
    all_groups = metrics.per_item(rows)
    tables = run_dir / "tables"
    tables.mkdir(exist_ok=True)
    banner = (["> **DRY RUN: scripted fake answers and fake token counts. Nothing here is a result.**", ""]
              if meta.get("dry_run") else [])
    md = [f"# Evaluation report: {run_dir.name}", ""] + banner + [
          f"Commit `{meta['git_commit'][:10]}`{' (uncommitted changes)' if meta['git_dirty'] else ''} · dataset "
          f"`{meta['dataset_hash']}` · model `{meta['default_model']}` · trials per item: {meta['trials']} · "
          f"generated runs: {len(rows)}", "",
          "Success is the deterministic task-success label. Headline tables use the **code-graded** items only; "
          "rubric items (B03, B09) are shown separately with their code checks only, because their judge and "
          "human grading are pending. Missing measurements are shown as n/a, never as 0.",
          "Conditional success counts operational runs only; end-to-end success also counts infrastructure failures "
          "(API errors, crashes) as failures. Strict success also requires source compliance (citation and, where "
          "the item asks for it, the observation date). Costs count everything spent: failed attempts and superseded "
          "runs included, on all items (qualitative ones too).", ""]

    # operational completion
    ops = []
    for c in configs:
        mine = [r for r in rows if r["config"] == c]
        ok = sum(1 for r in mine if r["status"] == "ok")
        sup = sum(1 for x in superseded if x["config"] == c)
        ops.append([c, CONFIGS[c]["label"], len(mine), ok, _fmt(ok / len(mine), pct=True) if mine else "n/a", sup])
    md += ["## Operational completion",
           _table(["Config", "Architecture", "Runs", "Completed", "Rate", "Superseded records (spend kept)"], ops), ""]

    # Table A
    passes = metrics.pass_table(groups)
    costs = {c: metrics.cost_summary(rows, c, superseded) for c in configs}              # all items, all spend
    code_costs = {c: metrics.cost_summary(code_rows, c, [x for x in superseded
                                                         if x["item_id"] in {r["item_id"] for r in code_rows}])
                  for c in configs}
    a_rows, a_csv = [], []
    for c in configs:
        answer_rows = [r for r in code_rows if r["config"] == c and r["disposition"] == "answer" and r["grade"]["operational"]]
        values = [v for r in answer_rows for v in r["grade"]["checks"].get("values", [])]
        num_acc = (sum(1 for v in values if v["matched"]) / len(values)) if values else None
        wrong = (sum(1 for r in answer_rows if r["grade"]["failure"] in ("wrong_or_missing_value", "wrong_value_prohibited"))
                 / len(answer_rows)) if answer_rows else None
        grounded = [r["grade"]["grounded"] for r in answer_rows if r["grade"]["success"] and r["grade"]["grounded"] is not None]
        source = [r["grade"].get("source_compliance") for r in answer_rows if r["grade"].get("source_compliance") is not None]
        p, k, kc = passes.get(c, {}), costs[c], code_costs[c]
        rate = metrics.success_rate(groups, c)
        e2e = metrics.success_rate(e2e_groups, c)
        strict = metrics.success_rate(strict_groups, c)
        ci = metrics.bootstrap_ci(groups, c)
        row = [c, _fmt(rate, True) + (f" [{_fmt(ci[0], True)}, {_fmt(ci[1], True)}]" if ci else ""),
               _fmt(e2e, True), _fmt(strict, True), _fmt((sum(source) / len(source)) if source else None, True),
               _fmt(num_acc, True), _fmt(wrong, True),
               _fmt((sum(grounded) / len(grounded)) if grounded else None, True),
               _fmt(p.get("pass@3"), True), _fmt(p.get("pass^3"), True), _fmt(p.get("pass@5"), True), _fmt(p.get("pass^5"), True),
               _fmt(k.get("mean_total_tokens")), _fmt(k.get("latency_mean_s")), _fmt(k.get("user_latency_mean_s")),
               _fmt(k.get("mean_cost_usd")), _fmt(kc.get("cost_per_success_usd")), _fmt(kc.get("tokens_per_success"))]
        a_rows.append(row)
        a_csv.append({"config": c, "success_conditional": rate, "success_end_to_end": e2e, "success_strict": strict,
                      "numerical_accuracy": num_acc, "wrong_value_rate": wrong,
                      **{key: p.get(key) for key in p}, **{f"all_items_{key}": v for key, v in k.items()},
                      **{f"code_items_{key}": v for key, v in kc.items()}})
    md += ["## Table A: primary comparison (code-graded items; costs on all items)",
           "Success: conditional (operational runs) with a 95% bootstrap interval over base questions; end-to-end "
           "(infrastructure failures count as failures); strict (also source-compliant). Grounded = share of "
           "successful answers whose figures also appear in that run's tool outputs (n/a for the standalone LLM). "
           "Tokens/query and cost/query: all items, all attempts and superseded runs. Latency: the attempt that "
           "answered; user latency: all attempts. Cost/success and tokens/success: actual spend on code-graded "
           "items / their successes. pass@5/pass^5 need 5 trials.",
           _table(["Config", "Success (conditional) [95% CI]", "Success (end-to-end)", "Success (strict)",
                   "Source compliance", "Numerical accuracy", "Wrong-value rate", "Grounded successes",
                   "pass@3", "pass^3", "pass@5", "pass^5", "Tokens/query", "Latency (s)", "User latency (s)",
                   "Cost/query ($)", "Cost/success ($)", "Tokens/success"], a_rows), ""]
    spend = [[c, _fmt(costs[c].get("actual_tokens")), _fmt(costs[c].get("actual_cost_usd")), costs[c].get("runs"),
              costs[c].get("runs", 0) - costs[c].get("operational_runs", 0), costs[c].get("superseded_records")]
             for c in configs]
    md += ["### Actual spend (generation only; judge spend is in judgments.jsonl and the spend ledger)",
           _table(["Config", "Tokens", "Cost ($)", "Graded runs", "Failed runs (spend kept)", "Superseded records (spend kept)"],
                  spend), ""]
    _csv(tables / "table_a_primary.csv", a_csv)

    # pass@k curve table
    ks = sorted({int(key.split("@")[1]) for p in passes.values() for key in p if key.startswith("pass@")})
    md += ["## pass@k and pass^k by k (code-graded items)",
           _table(["Config"] + [f"pass@{k}" for k in ks] + [f"pass^{k}" for k in ks],
                  [[c] + [_fmt(passes[c].get(f"pass@{k}"), True) for k in ks] + [_fmt(passes[c].get(f"pass^{k}"), True) for k in ks]
                   for c in configs if c in passes]), ""]

    # Table B
    # (new, base, what the pair isolates). Ablations: each pair differs in exactly one component (evals/configs.py).
    pairs = [("B", "A", "tools and data"), ("C1", "A", "multi-agent system vs no tools"),
             ("C1", "B", "multi-agent orchestration vs one tool agent")] + ABLATION_PAIRS
    b_rows, b_csv = [], []
    for new, base, isolates in pairs:
        if base in configs and new in configs:
            inc = metrics.incremental(costs[base], metrics.success_rate(groups, base), costs[new], metrics.success_rate(groups, new))
            e2e_gain = metrics._diff(metrics.success_rate(e2e_groups, new), metrics.success_rate(e2e_groups, base))
            ci = metrics.bootstrap_ci(groups, new, other=base)
            b_rows.append([f"{new} vs {base}", isolates, _fmt(inc.get("success_gain_pp"), digits=3) + " pp" +
                           (f" [{100 * ci[0]:.1f}, {100 * ci[1]:.1f}]" if ci else ""),
                           (_fmt(100 * e2e_gain, digits=3) + " pp") if e2e_gain is not None else "n/a",
                           _fmt(inc.get("token_multiplier")), _fmt(inc.get("extra_tokens")), _fmt(inc.get("extra_latency_s")),
                           _fmt(inc.get("extra_cost_usd")), _fmt(inc.get("extra_cost_per_additional_success_usd")), inc.get("status")])
            b_csv.append({"comparison": f"{new} vs {base}", "isolates": isolates, "success_gain_end_to_end": e2e_gain, **inc})
    md += ["## Table B: incremental value",
           "Gain in task success (conditional, percentage points, 95% bootstrap interval of the paired difference over "
           "base questions) and the end-to-end gain. Extra tokens, latency (user latency) and cost per query use all "
           "items and all spend. Per-success costs only when the gain is positive. Ablation pairs differ in one "
           "component only: C1 vs C2 = AI judge; C2 vs C5 = revision loop (C5 is an ablation of C2, not of C1); "
           "C5 vs C6 = single-pass checks; C1 vs C6 = the whole validator.",
           _table(["Comparison", "Isolates", "Success gain", "End-to-end gain", "Token multiplier", "Extra tokens",
                   "Extra latency (s)", "Extra cost ($)", "Extra cost per additional success ($)", "Status"], b_rows), ""]
    _csv(tables / "table_b_incremental.csv", b_csv)

    # Table C: by complexity (all items; rubric items flagged)
    c_rows = []
    for cx in COMPLEXITY_ORDER:
        cells = [cx + (" *" if cx in ("qualitative", "multi_domain_synthesis") else "")]
        for c in configs:
            cells.append(_fmt(metrics.success_rate(all_groups, c, lambda g, cx=cx: g["complexity"] == cx), True))
        c_rows.append(cells)
    md += ["## Table C: task success by query complexity",
           "\\* rubric items: code checks only (numbers and companies); judge and human grading pending.",
           _table(["Complexity"] + configs, c_rows), ""]
    cc_rows, cc_csv = [], []
    for cx in COMPLEXITY_ORDER:
        cells = [cx]
        for c in configs:
            k = metrics.cost_summary([r for r in rows if r["complexity"] == cx], c,
                                     [x for x in superseded if x["config"] == c and
                                      x["item_id"] in {r["item_id"] for r in rows if r["complexity"] == cx}])
            cells.append(f"{_fmt(k.get('mean_total_tokens'))} tok · {_fmt(k.get('user_latency_mean_s'))} s · "
                         f"${_fmt(k.get('mean_cost_usd'))}" if k else "n/a")
            if k:
                cc_csv.append({"complexity": cx, "config": c, **k})
        cc_rows.append(cells)
    md += ["## Computational cost by query complexity (all items, all spend)",
           "Mean per query: tokens · user latency · cost ($; n/a until prices are filled).",
           _table(["Complexity"] + configs, cc_rows), ""]
    _csv(tables / "table_cost_by_complexity.csv", cc_csv)

    # Trajectory
    t_rows = []
    for c in configs:
        mine = [r for r in rows if r["config"] == c and r["grade"]["operational"] and r["grade"]["trajectory"].get("applicable")]
        if not mine:
            t_rows.append([c] + ["n/a"] * 8)
            continue
        tr = [r["grade"]["trajectory"] for r in mine]
        avg = lambda key: metrics._avg(t.get(key) for t in tr)
        t_rows.append([c, _fmt(avg("tool_calls")), _fmt(avg("efficiency")), _fmt(avg("tool_use_accuracy"), True),
                       _fmt(metrics._avg(1.0 if t.get("required_tools_ok") else 0.0 for t in tr), True),
                       _fmt(metrics._avg(None if t.get("tool_args_ok") is None else float(t["tool_args_ok"]) for t in tr), True),
                       _fmt(avg("redundant_calls")), _fmt(avg("routing_recall"), True), _fmt(avg("routing_precision"), True)])
    md += ["## Trajectory (tier 2)",
           "Path length = number of tool calls. Efficiency = shortest known valid path / actual path, 0 for failed runs. "
           "Tool-use accuracy = share of tool calls that returned without error. Routing applies to the pipeline only.",
           _table(["Config", "Tool calls", "Efficiency", "Tool-use accuracy", "Required tools used",
                   "Required arguments right", "Redundant calls", "Routing recall", "Routing precision"], t_rows), ""]

    corrupt = Counter(r["config"] for r in rows if r["grade"].get("corrupt_success"))
    if corrupt:
        md += ["Corrupt successes (right answer without the required tools or with wrong tool arguments): " +
               ", ".join(f"{c}: {n}" for c, n in corrupt.items()), ""]

    # Pipeline component cost
    comp = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["system"] == "pipeline" and r["grade"]["operational"]:
            for name, slot in (r["usage"].get("by_component") or {}).items():
                comp[r["config"]][name].append(slot)
    for c, parts in comp.items():
        md += [f"### Where {c}'s model calls go (mean per query)",
               _table(["Component", "Model calls", "Input tokens", "Output tokens", "Model seconds"],
                      [[n, _fmt(metrics._avg(s["calls"] for s in v)), _fmt(metrics._avg(s["input_tokens"] for s in v)),
                        _fmt(metrics._avg(s["output_tokens"] for s in v)), _fmt(metrics._avg(s["seconds"] for s in v))]
                       for n, v in sorted(parts.items())]), ""]

    # robustness and failures
    rob = metrics.paraphrase_robustness(groups)
    md += ["## Paraphrase robustness (code-graded items)",
           _table(["Config", "Mean variant success", "Mean worst variant", "Mean spread", "Tasks where all variants always pass"],
                  [[c, _fmt(v["mean_variant_success"], True), _fmt(v["mean_worst_variant"], True), _fmt(v["mean_spread"], True),
                    _fmt(v["all_variants_always_pass"], True)] for c, v in rob.items()]), ""]
    fails = defaultdict(Counter)
    for r in rows:
        if not r["grade"]["success"]:
            fails[r["config"]][r["grade"]["failure"]] += 1
    md += ["## Failure distribution (all items)",
           _table(["Config", "Failures by type"], [[c, ", ".join(f"{k}: {v}" for k, v in fails[c].most_common())] for c in configs]), ""]

    # break-even
    if "B" in configs and "C1" in configs:
        inc = metrics.incremental(costs["B"], metrics.success_rate(groups, "B"), costs["C1"], metrics.success_rate(groups, "C1"))
        be = metrics.break_even((inc.get("success_gain_pp") or 0) / 100 if inc.get("success_gain_pp") is not None else None,
                                inc.get("extra_cost_usd"))
        md += ["## Break-even (C1 vs B)",
               "Net expected benefit per query = gain in success probability x value of avoiding one wrong answer - extra "
               "generation cost. No single value of a wrong answer is assumed; latency cost is not priced.",
               _table(["Value of avoiding a wrong answer ($)", "Net benefit per query ($)"],
                      [[b["value_of_avoiding_error_usd"], _fmt(b["net_benefit_per_query_usd"])] for b in be]) if be
               else "Pending: needs prices in evals/prices.yaml.", ""]

    # rubric items with the offline judge (provisional)
    rubric = [r for r in rows if r["grading"] == "code+judge"]
    if rubric:
        judged = [dict(r, grade=dict(r["grade"], success=r["grade"]["success_with_judge"]))
                  for r in rubric if r["grade"].get("success_with_judge") is not None]
        jg = metrics.per_item(judged) if judged else {}
        jp = metrics.pass_table(jg) if jg else {}
        r_rows = []
        for c in configs:
            mine = [r for r in rubric if r["config"] == c and r["grade"]["operational"]]
            if not mine:
                continue
            n_judged = sum(1 for r in mine if r["grade"].get("success_with_judge") is not None)
            r_rows.append([c, len(mine), n_judged,
                           _fmt(metrics.success_rate(metrics.per_item(mine), c), True),
                           _fmt(metrics.success_rate(jg, c), True) if n_judged else "pending",
                           _fmt(jp.get(c, {}).get("pass^3"), True) if n_judged else "pending"])
        md += ["## Rubric items (B03, B09): PROVISIONAL",
               "Code checks only vs code checks plus the offline LLM judge (J5, combined mitigations). Judge verdicts are provisional until "
               "calibrated against human labels (agreement > 80%, kappa > 0.6). Unjudged answers are never counted as passes.",
               _table(["Config", "Runs", "Judged", "Code checks only", "Code + judge (provisional)", "pass^3 (provisional)"], r_rows), ""]

    md += ["## Pending (not run yet)", "\n".join(f"- Table {p}" for p in PENDING), ""]
    _plots(run_dir, configs, passes, costs, groups, all_groups, code_costs)
    md += ["Plots: `plots/` (pass@k vs pass^k; success vs tokens, latency and cost; success by complexity; "
           "tokens by component; tokens per successful answer). All built from saved files, no API calls."]
    path = run_dir / "report.md"
    path.write_text("\n".join(md))
    return path


def _csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = sorted({k for r in rows for k in r})
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def _plots(run_dir, configs, passes, costs, groups, all_groups, code_costs=None) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    out = run_dir / "plots"
    out.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(6, 4))
    for c in configs:
        p = passes.get(c, {})
        ks = sorted(int(k.split("@")[1]) for k in p if k.startswith("pass@"))
        if ks:
            ax.plot(ks, [p[f"pass@{k}"] for k in ks], marker="o", label=f"{c} pass@k")
            ax.plot(ks, [p[f"pass^{k}"] for k in ks], marker="s", linestyle="--", label=f"{c} pass^k")
    ax.set_xlabel("k"); ax.set_ylabel("rate"); ax.set_ylim(0, 1.05); ax.legend(fontsize=7); ax.set_title("Capability (pass@k) vs reliability (pass^k)")
    fig.tight_layout(); fig.savefig(out / "pass_k.png", dpi=150); plt.close(fig)
    for key, label, name in (("mean_total_tokens", "Mean tokens per query", "success_vs_tokens"),
                             ("user_latency_mean_s", "Mean user latency per query (s)", "success_vs_latency"),
                             ("mean_cost_usd", "Mean cost per query ($)", "success_vs_cost")):
        pts = [(costs[c].get(key), metrics.success_rate(groups, c), c) for c in configs]
        pts = [p for p in pts if p[0] is not None and p[1] is not None]
        if not pts:
            continue
        fig, ax = plt.subplots(figsize=(5, 4))
        for x, y, c in pts:
            ax.scatter(x, y); ax.annotate(c, (x, y), textcoords="offset points", xytext=(5, 5))
        ax.set_xscale("log"); ax.set_xlabel(label); ax.set_ylabel("Task success"); ax.set_ylim(0, 1.05)
        fig.tight_layout(); fig.savefig(out / f"{name}.png", dpi=150); plt.close(fig)
    # component overhead: mean tokens per query by component (all configs, from saved telemetry)
    rows = [json.loads(l) for l in (run_dir / "graded.jsonl").read_text().splitlines()]
    comp = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["grade"].get("operational"):
            for name, slot in (r["usage"].get("by_component") or {}).items():
                if slot.get("input_tokens") is not None:
                    comp[r["config"]][name].append(slot["input_tokens"] + (slot.get("output_tokens") or 0))
    if comp:
        names = sorted({n for c in comp.values() for n in c})
        fig, ax = plt.subplots(figsize=(7, 4))
        bottom = [0.0] * len(configs)
        for n in names:
            vals = [(sum(comp[c][n]) / len(comp[c][n])) if comp[c].get(n) else 0.0 for c in configs]
            ax.bar(configs, vals, bottom=bottom, label=n)
            bottom = [b + v for b, v in zip(bottom, vals)]
        ax.set_ylabel("Mean tokens per query"); ax.legend(fontsize=7); ax.set_title("Where the tokens go, by component")
        fig.tight_layout(); fig.savefig(out / "component_tokens.png", dpi=150); plt.close(fig)
    per = code_costs or costs
    per_success = [(c, per[c].get("tokens_per_success"), per[c].get("cost_per_success_usd")) for c in configs]
    if any(t for _, t, _ in per_success):
        fig, ax = plt.subplots(figsize=(5, 4))
        ax.bar([c for c, _, _ in per_success], [t or 0 for _, t, _ in per_success])
        ax.set_ylabel("Tokens per successful answer"); ax.set_title("Cost of a correct answer (tokens)")
        fig.tight_layout(); fig.savefig(out / "tokens_per_success.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    width = 0.8 / max(1, len(configs))
    for i, c in enumerate(configs):
        vals = [metrics.success_rate(all_groups, c, lambda g, cx=cx: g["complexity"] == cx) for cx in COMPLEXITY_ORDER]
        ax.bar([j + i * width for j in range(len(COMPLEXITY_ORDER))], [v or 0 for v in vals], width, label=c)
    ax.set_xticks([j + width * (len(configs) - 1) / 2 for j in range(len(COMPLEXITY_ORDER))])
    ax.set_xticklabels([c.replace("_", "\n") for c in COMPLEXITY_ORDER], fontsize=7)
    ax.set_ylabel("Task success"); ax.set_ylim(0, 1.05); ax.legend(fontsize=8); ax.set_title("Success by query complexity")
    fig.tight_layout(); fig.savefig(out / "success_by_complexity.png", dpi=150); plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    print(f"report -> {build(args.run_dir)}")


if __name__ == "__main__":
    main()
