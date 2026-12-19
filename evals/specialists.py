"""Table D: each specialist standalone, the standalone LLM on the same questions, and the specialist inside the pipeline.

    python -m evals.specialists --standalone evals/results/specialists --pipeline evals/results/prelim

--standalone  a graded run of evals/specialists_v1.yaml with configs S (specialist) and A (standalone LLM)
--pipeline    a graded run of dataset_v2.yaml with a pipeline config (C1 by default); each agent's own text in
              those runs is graded against `component_expected`, so coordinator or compiler errors are not
              blamed on the specialist (and the reverse)
Either may be omitted. Output: <standalone or pipeline dir>/specialists.md and tables/table_d_specialists.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from evals import dataset, metrics
from evals.graders import _Doc, evaluate_value, grade

AGENTS = ("fundamental", "macro", "quant")


def _latest(path: Path) -> list[dict]:
    latest = {}
    for line in path.read_text().splitlines():
        row = json.loads(line)
        latest[(row["config"], row["item_id"], row["trial"])] = row
    return list(latest.values())


# ---------------------------------------------------------------- in-pipeline

def component_success(item, agent: str, text: str) -> bool:
    """Grade one agent's own text from a pipeline run against that agent's share of the item."""
    entries = (item.spec.get("component_expected") or {}).get(agent)
    if entries == "item":  # single-agent item: the agent's text must meet the item's own rules
        return bool(grade(item, {"status": "ok", "answer": text, "system": "specialist", "tools": []})["success"])
    resolved = [dataset.resolve_value(e, item.as_of) for e in entries or []]
    doc = _Doc(text)
    groups = defaultdict(list)
    for entry in resolved:
        groups[entry.get("group", entry["name"])].append(entry)
    # same context rules as the final answer: unit, sign, company, metric, period, no contradiction
    return all(any(evaluate_value(doc, e, item.question)["matched"] for e in members) for members in groups.values())


def in_pipeline(pipeline_dir: Path, config: str = "C1") -> tuple[list[dict], dict]:
    items = {i.id: i for i in dataset.for_run(pipeline_dir)}
    runs = [r for r in _latest(pipeline_dir / "runs.jsonl") if r["config"] == config and r["status"] == "ok"]
    graded = {(r["config"], r["item_id"], r["trial"]): r for r in _latest(pipeline_dir / "graded.jsonl")} \
        if (pipeline_dir / "graded.jsonl").is_file() else {}
    rows, attribution = [], Counter()
    for run in runs:
        item = items[run["item_id"]]
        owners = item.spec.get("component_expected") or {}
        results = (run.get("detail") or {}).get("agent_results") or {}
        verdicts = {}
        for agent in owners:
            text = (results.get(agent) or {}).get("text")
            called = text is not None
            ok = called and component_success(item, agent, text or "")
            verdicts[agent] = ok
            usage = (run.get("usage") or {}).get("by_component", {}).get(agent) or {}
            seconds = sum(n["seconds"] for n in run.get("nodes") or [] if n.get("component") == agent) or None
            rows.append({"config": "in_pipeline", "agent": agent, "item_id": f"{run['item_id']}:{agent}",
                         "base_id": run["base_id"], "trial": run["trial"], "success": ok, "called": called,
                         "tokens": None if usage.get("input_tokens") is None else usage["input_tokens"] + usage["output_tokens"],
                         "seconds": seconds})
        final = graded.get((run["config"], run["item_id"], run["trial"]))
        if final is not None and owners:
            final_ok = final["grade"]["success"]
            parts_ok = all(verdicts.values())
            attribution[("final ok" if final_ok else "final failed") + (", all specialists right" if parts_ok
                                                                         else ", a specialist wrong or not called")] += 1
    return rows, dict(attribution)


# ---------------------------------------------------------------- report

def build(standalone_dir: Path | None, pipeline_dir: Path | None, config: str = "C1") -> Path:
    md = ["# Table D: individual specialist performance", "",
          "Standalone = the specialist given a well-formed request (no coordinator, validator or compiler). "
          "LLM = the standalone LLM (config A) on the same questions. In-pipeline = the same agent's own text inside "
          f"{config} runs, graded on its share of each answer. Code-graded items only; the qualitative item (SF5) needs "
          "the offline judge and is excluded here.", ""]
    table, csv_rows = [], []
    graded = [r for r in _latest(standalone_dir / "graded.jsonl")] if standalone_dir else []
    graded = [r for r in graded if r["grading"] == "code"]
    pipe_rows, attribution = in_pipeline(pipeline_dir, config) if pipeline_dir else ([], {})
    for agent in AGENTS:
        cells = {"agent": agent}
        for cfg, tag in (("S", "standalone"), ("A", "llm")):
            mine = [r for r in graded if r["config"] == cfg and r.get("agent") == agent]
            if not mine:
                continue
            groups = metrics.per_item(mine)
            passes = metrics.pass_table(groups).get(cfg, {})
            cost = metrics.cost_summary(mine, cfg)
            values = [v for r in mine if r["grade"]["operational"] for v in r["grade"]["checks"].get("values", [])]
            fails = Counter(r["grade"]["failure"] for r in mine if not r["grade"]["success"])
            cells.update({
                f"{tag}_success": metrics.success_rate(groups, cfg),
                f"{tag}_numerical_accuracy": (sum(1 for v in values if v["matched"]) / len(values)) if values else None,
                f"{tag}_pass@3": passes.get("pass@3"), f"{tag}_pass^3": passes.get("pass^3"),
                f"{tag}_pass@5": passes.get("pass@5"), f"{tag}_pass^5": passes.get("pass^5"),
                f"{tag}_tokens": cost.get("mean_total_tokens"), f"{tag}_latency_s": cost.get("latency_mean_s"),
                f"{tag}_cost_usd": cost.get("mean_cost_usd"),
                f"{tag}_top_failure": fails.most_common(1)[0][0] if fails else None,
            })
        mine = [r for r in pipe_rows if r["agent"] == agent]
        if mine:
            by_item = defaultdict(list)
            for r in mine:
                by_item[r["item_id"]].append(r["success"])
            cells["in_pipeline_success"] = metrics._avg(sum(v) / len(v) for v in by_item.values())
            cells["in_pipeline_called"] = sum(r["called"] for r in mine) / len(mine)
            n_min = min(len(v) for v in by_item.values())
            for k in (3, 5):
                if k <= n_min:
                    cells[f"in_pipeline_pass^{k}"] = metrics._avg(metrics.pass_hat_k(len(v), sum(v), k) for v in by_item.values())
            cells["in_pipeline_tokens"] = metrics._avg(r["tokens"] for r in mine)
            cells["in_pipeline_seconds"] = metrics._avg(r["seconds"] for r in mine)
        csv_rows.append(cells)
        f = lambda key, pct=True: _fmt(cells.get(key), pct)
        table.append([agent, f("standalone_success"), f("llm_success"), f("standalone_numerical_accuracy"),
                      f("standalone_pass@3"), f("standalone_pass^3"), f("standalone_pass^5"),
                      f("standalone_tokens", False), f("standalone_latency_s", False), f("standalone_cost_usd", False),
                      f("in_pipeline_success"), f("in_pipeline_pass^3"), f("in_pipeline_called"),
                      cells.get("standalone_top_failure") or "n/a"])
    md.append(_table(["Agent", "Standalone success", "LLM success (same Qs)", "Numerical accuracy", "pass@3", "pass^3",
                      "pass^5", "Tokens/query", "Latency (s)", "Cost ($)", "In-pipeline success", "In-pipeline pass^3",
                      "Called when needed", "Top failure"], table))
    if attribution:
        md += ["", "## Where pipeline answers went wrong",
               "Each pipeline run with component expectations, split by whether the final answer passed and whether "
               "every specialist's own text was right. 'Final failed, all specialists right' points at the coordinator "
               "or compiler; the reverse points at the specialists.", "",
               _table(["Outcome", "Runs"], [[k, v] for k, v in sorted(attribution.items())])]
    out_dir = standalone_dir or pipeline_dir
    (out_dir / "tables").mkdir(exist_ok=True)
    with (out_dir / "tables" / "table_d_specialists.csv").open("w", newline="") as fh:
        keys = sorted({k for r in csv_rows for k in r})
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        writer.writerows(csv_rows)
    path = out_dir / "specialists.md"
    path.write_text("\n".join(md) + "\n")
    return path


def _fmt(v, pct=True):
    if v is None:
        return "n/a"
    return f"{100 * v:.1f}%" if pct else (f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3g}")


def _table(headers, rows):
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--standalone", type=Path, default=None)
    parser.add_argument("--pipeline", type=Path, default=None)
    parser.add_argument("--config", default="C1")
    args = parser.parse_args()
    if not args.standalone and not args.pipeline:
        parser.error("give --standalone and/or --pipeline")
    print(f"table D -> {build(args.standalone, args.pipeline, args.config)}")


if __name__ == "__main__":
    main()
