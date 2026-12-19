"""Run configurations in parallel, one trial round at a time, inside a fixed dollar budget (one API key's credit).

    python -m evals.final_budget --base evals/results/final-key1 --items evals/final/layer2_items.txt \
        --configs A B C1 C5 --trials 3 --budget 20 --pilot evals/results/final-key1-pilot --concurrency 4

Why rounds: if the money runs out, every configuration must still have the same questions and the same number of
trials. So all configs run trial 1 (in parallel, one process and folder per config), then trial 2, then trial 3.
Before each round the driver predicts its cost from the latest measured cost per run (the pilot first, then the
previous round, by question complexity) and does NOT start the round if spent + predicted would pass the budget.
Each process also gets a hard dollar cap of 1.5x its predicted share (--max-cost), so a bad estimate stops early
instead of draining the key; a config stopped that way is reported and its round is not counted as complete.

Spend is read from the run records themselves (usage_all_attempts.cost_usd, failed attempts included), so a
resumed command knows what was already spent. Dry run: --dry-run (scripted answers, cost 0).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

from evals import dataset

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "evals" / "dataset_v3_bank.yaml"


def records(folder: Path) -> list[dict]:
    path = folder / "runs.jsonl"
    return [json.loads(l) for l in path.read_text().splitlines()] if path.is_file() else []


def run_cost(r: dict) -> float:
    return ((r.get("usage_all_attempts") or r.get("usage") or {}).get("cost_usd")) or 0.0


def spent(base: Path, configs: list[str]) -> float:
    return sum(run_cost(r) for c in configs for r in records(base / c))


def per_run_estimate(rows: list[dict], cls_of: dict[str, str]) -> dict[str, float]:
    """Mean cost per run by complexity class, with the config mean under the key '*'."""
    by = defaultdict(list)
    for r in rows:
        by[cls_of.get(r["item_id"], "?")].append(run_cost(r))
        by["*"].append(run_cost(r))
    return {k: sum(v) / len(v) for k, v in by.items() if v}


def predict(est: dict[str, float], items: list) -> float:
    return sum(est.get(i.complexity, est.get("*", 0.0)) for i in items)


def done(folder: Path, trial: int) -> set[str]:
    return {r["item_id"] for r in records(folder) if r["trial"] == trial and r["status"] == "ok"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, required=True, help="one sub-folder per config is created here")
    ap.add_argument("--items", type=Path, required=True)
    ap.add_argument("--configs", nargs="+", required=True)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--budget", type=float, required=True, help="dollars for this command's configs, all rounds")
    ap.add_argument("--pilot", type=Path, help="pilot base folder (<pilot>/<config>) for the first estimate")
    ap.add_argument("--first-cap", type=float, default=None,
                    help="pilot only: dollars per config process when nothing has been measured yet")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--reasoning-effort", default="none")
    ap.add_argument("--parallel", type=int, default=4,
                    help="most config processes at once (each loads its own data; a 2-core Codespace stops processes "
                         "when all 9 run together)")
    ap.add_argument("--restarts", type=int, default=3,
                    help="restart a config process stopped by a signal (exit < 0), resuming where it stopped")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    ids = args.items.read_text().split()
    items_all = dataset.load(BANK, resolve=False)
    cls_of = {i.id: i.complexity for i in items_all}
    plan = {c: [i for i in items_all if i.id in set(ids) and (c != "S" or i.spec.get("agent"))] for c in args.configs}
    args.base.mkdir(parents=True, exist_ok=True)
    log = open(args.base / "budget_log.txt", "a")

    def say(msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()

    for t in range(1, args.trials + 1):
        total = spent(args.base, args.configs)
        todo = {c: [i for i in plan[c] if i.id not in done(args.base / c, t)] for c in args.configs}
        if not any(todo.values()):
            say(f"trial {t}: already complete for every config (spent so far ${total:.2f})")
            continue
        estimates, prediction = {}, {}
        for c in args.configs:
            measured = [r for r in records(args.base / c) if r["status"] == "ok"]
            source = measured or (records(args.pilot / c) if args.pilot else [])
            estimates[c] = per_run_estimate(source, cls_of) if source else {}
            prediction[c] = predict(estimates[c], todo[c])
        unknown = [c for c in args.configs if todo[c] and not estimates[c]]
        if unknown and not args.dry_run and args.first_cap is None:
            say(f"STOP: no cost measurement for {unknown}; run the pilot first (--pilot).")
            sys.exit(1)
        need = sum(prediction.values())  # unmeasured configs (pilot only) are bounded by --first-cap each instead
        say(f"trial {t}: spent ${total:.2f}; this round predicted ${need:.2f} "
            f"({', '.join(f'{c} ${v:.2f}' for c, v in prediction.items())}); budget ${args.budget:.2f}")
        if total + need > args.budget:
            say(f"STOP before trial {t}: it would pass the budget. Every config has {t - 1} complete trial(s); "
                "report those (equal trials for every config).")
            break
        caps = {c: (max(0.25, 1.5 * prediction[c]) if estimates[c] else args.first_cap or 0.25)
                for c in args.configs if todo[c]}

        def launch(c: str, note: str = "") -> tuple:
            cmd = [sys.executable, "-m", "evals.run", "--dataset", str(BANK), "--items", *[i.id for i in plan[c]],
                   "--configs", c, "--trials", str(t), "--out", str(args.base / c),
                   "--concurrency", str(args.concurrency), "--reasoning-effort", args.reasoning_effort]
            # the cap is per process: a restart gets what is left of it, so restarts never raise the dollar limit
            left_cap = max(0.01, caps[c] - sum(run_cost(r) for r in records(args.base / c) if r["trial"] == t))
            cmd += ["--dry-run"] if args.dry_run else ["--max-cost", f"{left_cap:.2f}"]
            out = open(args.base / f"{c}.log", "a")
            left = [i for i in plan[c] if i.id not in done(args.base / c, t)]
            say(f"  start {c}{note}: {len(left)} runs, cap ${left_cap:.2f} (log {args.base / c}.log)")
            return subprocess.Popen(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT), out

        queue = [c for c in args.configs if todo[c]]
        queue.sort(key=lambda c: -prediction[c])  # heaviest first, so the slowest does not start last
        running, tries, incomplete = {}, {c: 0 for c in queue}, []
        while queue or running:
            while queue and len(running) < max(1, args.parallel):
                c = queue.pop(0)
                running[c] = launch(c)
            time.sleep(0.2 if args.dry_run else 2)
            for c in [c for c, (p, _) in running.items() if p.poll() is not None]:
                p, out = running.pop(c)
                out.close()
                left = [i for i in plan[c] if i.id not in done(args.base / c, t)]
                spent_c = sum(run_cost(r) for r in records(args.base / c) if r["trial"] == t)
                say(f"  {c} trial {t}: exit {p.returncode}, {len(plan[c]) - len(left)}/{len(plan[c])} ok, ${spent_c:.2f}")
                if left and p.returncode < 0 and tries[c] < args.restarts:
                    tries[c] += 1
                    say(f"  {c} was stopped from outside (signal {-p.returncode}); restart {tries[c]}/{args.restarts}")
                    running[c] = launch(c, f" (restart {tries[c]})")
                elif left:
                    incomplete.append(c)
        if incomplete:
            say(f"trial {t} INCOMPLETE for {incomplete} (errors, rate limits or the per-process cap). Re-run the same "
                "command to resume; finished runs are skipped. Do not report trial "
                f"{t} until it is complete for every config.")
            sys.exit(2)
    say(f"finished: spent ${spent(args.base, args.configs):.2f} of ${args.budget:.2f}")


if __name__ == "__main__":
    main()
