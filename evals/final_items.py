"""Fixed item lists for the final evaluation (evals/findings/final_execution_plan.md). Free; no model calls.

    python -m evals.final_items            # writes evals/final/pilot_items.txt and evals/final/layer2_items.txt
    python -m evals.final_items --check    # verifies the committed lists still match the dataset (same ids, same seed)
    python -m evals.final_items --project evals/results/final-pilot --concurrency 6   # tokens/cost/time per phase
    python -m evals.final_items --merge OUT PART1 PART2 ...    # combine per-config folders from parallel processes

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


FAST_PHASES = [("Fast plan f2: 240 questions x 3 trials, one process per config (wall = slowest config)",
                "layer2_items.txt", ["A", "A2", "B", "C1", "C2", "C2R1", "C5", "C6", "S"], 3)]


def project(pilot_dir: Path, concurrency: int, fast: bool = False) -> None:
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
    if fast:  # parallel folders <pilot>/<config>: read them all
        rows = [json.loads(l) for d in pilot_dir.parent.glob("*/") if (d / "runs.jsonl").is_file()
                and d.name != "all" for l in (d / "runs.jsonl").read_text().splitlines()]
    for name, list_file, configs, trials in (FAST_PHASES if fast else PHASES):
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
            grand["tokens"] += tok; grand["cost"] += cost
            grand["hours"] = max(grand["hours"], hours) if fast else grand["hours"] + hours
            grand["cost_known"] &= known
            print(f"  {c}: {runs} runs, ~{tok / 1e6:.1f}M tokens, cost {'$%.2f' % cost if known else 'unknown'}, "
                  f"~{hours:.1f} h at concurrency {concurrency}")
    print(f"== Total generation: ~{grand['tokens'] / 1e6:.0f}M tokens, cost "
          f"{'$%.2f' % grand['cost'] if grand['cost_known'] else 'unknown'}, ~{grand['hours']:.1f} h. "
          "Set each phase's --max-tokens to about 1.5x its line above.")


SETUP_KEYS = ("git_commit", "dataset_hash", "oracle_hash", "snapshots", "prompts", "reasoning_effort",
              "default_model", "components", "dry_run")


def merge(out: Path, parts: list[Path]) -> None:
    """Combine per-configuration folders (run in parallel processes) into one folder for grading and reports.
    Refuses unless every part has the same setup (commit, dataset, oracle, data, prompts, model, effort)."""
    import json
    metas = [json.loads((p / "meta.json").read_text()) for p in parts]
    bad = [(str(p), k) for p, m in zip(parts, metas) for k in SETUP_KEYS if m.get(k) != metas[0].get(k)]
    if bad:
        raise SystemExit(f"setups differ, not merged: {bad}")
    keys = set()
    for p in parts:
        for line in (p / "runs.jsonl").read_text().splitlines():
            r = json.loads(line)
            keys.add((r["config"], r["item_id"], r["trial"]))
    clash = {k[0] for k in keys if sum(1 for p in parts if k[0] in json.loads((p / "meta.json").read_text())["configs"]) > 1}
    if clash:
        raise SystemExit(f"a configuration appears in more than one part: {sorted(clash)}")
    out.mkdir(parents=True, exist_ok=True)
    meta = dict(metas[0])
    meta["configs"] = {c: v for m in metas for c, v in m["configs"].items()}
    meta["trials"] = max(m["trials"] for m in metas)
    meta["merged_from"] = [str(p) for p in parts]
    (out / "meta.json").write_text(json.dumps(meta, indent=1, default=str))
    for name in ("runs.jsonl", "quality.jsonl", "judgments.jsonl"):
        lines = [l for p in parts if (p / name).is_file() for l in (p / name).read_text().splitlines()]
        if lines:
            (out / name).write_text("\n".join(lines) + "\n")
    superseded = [x for p in parts if (p / "superseded.json").is_file() for x in json.loads((p / "superseded.json").read_text())]
    (out / "superseded.json").write_text(json.dumps(superseded))
    print(f"merged {len(parts)} folders ({', '.join(meta['configs'])}) -> {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--project", type=Path, help="a pilot folder: project the later phases from its telemetry")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--fast", action="store_true", help="with --project: the parallel fast plan")
    parser.add_argument("--merge", nargs="+", type=Path, metavar="DIR", help="OUT PART [PART ...]: combine folders")
    args = parser.parse_args()
    if args.merge:
        return merge(args.merge[0], args.merge[1:])
    if args.project:
        return project(args.project, args.concurrency, args.fast)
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
