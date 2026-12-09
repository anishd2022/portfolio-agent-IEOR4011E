"""Fixed item lists for the final evaluation (evals/findings/final_execution_plan.md). Free; no model calls.

    python -m evals.final_items            # writes evals/final/pilot_items.txt and evals/final/layer2_items.txt
    python -m evals.final_items --check    # verifies the committed lists still match the dataset (same ids, same seed)
    python -m evals.final_items --project evals/results/final-pilot --concurrency 6   # tokens/cost/time per phase

Both lists are drawn from dataset_v3_bank.yaml by question complexity (the comparison the report preserves:
simple, single-domain calculation, multi-domain independent vs dependent vs synthesis, qualitative, ambiguous),
then spread across categories in proportion to their size, with a fixed seed. Every configuration runs the same list.

  pilot   3 per complexity class (21 items): enough to measure tokens, latency and failures per class.
  layer2  240 items for pass^3 and the ablations: ALL 49 multi_domain_dependent items, 49 multi_domain_independent
          (matched in size so the dependent-vs-independent comparison has equal n), 30 synthesis, 40 single-domain
          calculations, 35 simple facts, 34 ambiguous/unsupported (gap, refuse, clarify, inform), all 3 qualitative.
"""

from __future__ import annotations

import argparse
import random
from collections import defaultdict
from pathlib import Path

from evals import dataset

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "evals" / "dataset_v3_bank.yaml"
OUT = ROOT / "evals" / "final"
SEED = 11
PILOT = {"simple_fact": 3, "single_domain_calc": 3, "multi_domain_independent": 3, "multi_domain_dependent": 3,
         "multi_domain_synthesis": 3, "ambiguous_or_unsupported": 3, "qualitative": 3}
LAYER2 = {"simple_fact": 35, "single_domain_calc": 40, "multi_domain_independent": 49, "multi_domain_dependent": 49,
          "multi_domain_synthesis": 30, "ambiguous_or_unsupported": 34, "qualitative": 3}


def draw(items: list, quotas: dict[str, int], seed: int = SEED) -> list[str]:
    rng = random.Random(seed)
    by_class: dict[str, list] = defaultdict(list)
    for item in items:
        by_class[item.complexity].append(item)
    picked = []
    for cls in sorted(quotas):
        pool, n = by_class[cls], quotas[cls]
        if n >= len(pool):
            picked += pool
            continue
        cats: dict[str, list] = defaultdict(list)
        for item in pool:
            cats[(item.spec.get("category"), item.disposition)].append(item)
        quota = {k: max(1, round(n * len(v) / len(pool))) for k, v in cats.items()}
        while sum(quota.values()) > n:
            k = max(quota, key=lambda c: (quota[c], str(c)))
            quota[k] -= 1
        while sum(quota.values()) < n:
            k = max(cats, key=lambda c: (len(cats[c]) - quota[c], str(c)))
            quota[k] += 1
        for k in sorted(cats, key=str):
            picked += rng.sample(cats[k], min(quota[k], len(cats[k])))
    order = {item.id: pos for pos, item in enumerate(items)}
    return sorted((i.id for i in picked), key=order.__getitem__)


def lists() -> dict[str, list[str]]:
    items = dataset.load(BANK, resolve=False)
    return {"pilot_items.txt": draw(items, PILOT), "layer2_items.txt": draw(items, LAYER2)}


PHASES = [  # (name, item list or None for the whole bank, configs, trials) -- see final_execution_plan.md
    ("Phase 2: layer 1 breadth", None, ["A", "B", "C5", "C1"], 1),
    ("Phase 3: layer 2 reliability + ablations", "layer2_items.txt",
     ["A", "A2", "B", "C1", "C2", "C2R1", "C5", "C6", "S"], 3),   # S runs in its own folder (runner keeps owned items only)
]


def project(pilot_dir: Path, concurrency: int) -> None:
    """Projection from the measured pilot, by complexity class (a pilot run stands for every item of its class;
    a class with no pilot run falls back to the config average). Uses usage_all_attempts, so failed attempts count.
    S only covers items owned by one specialist and is read from <pilot>-S. Wall time = sequential / concurrency."""
    import json
    items = dataset.load(BANK, resolve=False)
    cls_of = {i.id: i.complexity for i in items}
    rows = []
    for d in (pilot_dir, pilot_dir.parent / (pilot_dir.name + "-S")):
        if (d / "runs.jsonl").is_file():
            rows += [json.loads(l) for l in (d / "runs.jsonl").read_text().splitlines()]
    grand = {"tokens": 0.0, "cost": 0.0, "hours": 0.0, "cost_known": True}
    for name, list_file, configs, trials in PHASES:
        plan = items if list_file is None else [i for i in items if i.id in set((OUT / list_file).read_text().split())]
        print(f"== {name}")
        for c in configs:
            mine = [r for r in rows if r["config"] == c]
            target = [i for i in plan if i.spec.get("agent")] if c == "S" else plan
            if not mine:
                print(f"  {c}: no pilot runs")
                continue
            by_cls: dict[str, list] = defaultdict(list)
            for r in mine:
                by_cls[cls_of.get(r["item_id"], "?")].append(r)
            tok = cost = sec = 0.0
            known = True
            for item in target:
                rs = by_cls.get(item.complexity) or mine
                use = [(r.get("usage_all_attempts") or r["usage"]) for r in rs]
                tok += sum(u.get("total_tokens") or 0 for u in use) / len(use) * trials
                if any(u.get("cost_usd") is None for u in use):
                    known = False
                else:
                    cost += sum(u["cost_usd"] for u in use) / len(use) * trials
                sec += sum(r["seconds"] for r in rs) / len(rs) * trials
            runs = len(target) * trials
            hours = sec / 3600 / concurrency
            grand["tokens"] += tok; grand["hours"] += hours; grand["cost"] += cost
            grand["cost_known"] &= known
            print(f"  {c}: {runs} runs, ~{tok / 1e6:.1f}M tokens, cost {'$%.2f' % cost if known else 'unknown'}, "
                  f"~{hours:.1f} h at concurrency {concurrency}")
    print(f"== Total generation: ~{grand['tokens'] / 1e6:.0f}M tokens, cost "
          f"{'$%.2f' % grand['cost'] if grand['cost_known'] else 'unknown'}, ~{grand['hours']:.1f} h. "
          "Set each phase's --max-tokens to about 1.5x its line above.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--project", type=Path, help="a pilot folder: project the later phases from its telemetry")
    parser.add_argument("--concurrency", type=int, default=6)
    args = parser.parse_args()
    if args.project:
        return project(args.project, args.concurrency)
    OUT.mkdir(exist_ok=True)
    for name, ids in lists().items():
        path = OUT / name
        if args.check:
            saved = path.read_text().split()
            if saved != ids:
                raise SystemExit(f"{path} does not match the dataset any more; do not mix lists across versions.")
            print(f"{name}: {len(ids)} items, matches")
        else:
            path.write_text("\n".join(ids) + "\n")
            print(f"{name}: {len(ids)} items -> {path}")


if __name__ == "__main__":
    main()
