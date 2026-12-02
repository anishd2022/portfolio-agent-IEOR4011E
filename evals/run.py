"""Generate answers: dataset items x configurations x trials. Grading is a separate step (evals.grade).

    python -m evals.run --pilot                                  # 5 items x A, B, C1, 1 trial + cost projection
    python -m evals.run --configs A B C1 --trials 3              # preliminary run (all 33 items)
    python -m evals.run --configs A B C1 --trials 5 --out evals/results/stage3
    python -m evals.run --out <same dir> ...                      # resumes: finished runs are skipped

Each run is one JSON line in <out>/runs.jsonl with the answer, the system's intermediate outputs,
every model call (tokens, latency, component) and every tool call. <out>/meta.json pins the code
commit, dataset hash, data snapshot hashes, prompt hashes and models. Every trial starts from fresh
state. A run that raises (API error, timeout) is retried up to RETRIES times; if it still fails it is
saved with status "error" and counted as operationally incomplete, not as a wrong answer; its tokens
are kept in usage_all_attempts. Resuming re-runs failed trials; the newest record per trial is graded.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import yaml

from agent import loop, telemetry
from evals import dataset, oracle, systems
from evals.configs import CONFIGS, PRIMARY

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evals" / "results"
PRICES = ROOT / "evals" / "prices.yaml"
RETRIES = 2
PILOT_ITEMS = ["B01-p1", "B07-p1", "B08-p1", "B10-p1", "B11-p1"]
_write_lock = threading.Lock()


# ---------------------------------------------------------------- one run

def run_one(config_id: str, item, trial: int) -> dict:
    """One trial. Failed attempts are retried; their model calls stay in the record so cost is complete."""
    config = CONFIGS[config_id]
    record = {
        "run_id": uuid.uuid4().hex[:12], "config": config_id, "system": config["system"],
        "item_id": item.id, "base_id": item.base_id, "trial": trial, "question": item.question,
        "as_of": item.as_of, "attempts": 0, "status": None, "error": None, "failed_attempts": [],
    }
    all_calls: list[dict] = []
    for attempt in range(1, RETRIES + 2):
        record["attempts"] = attempt
        started_at = datetime.now(timezone.utc).isoformat()
        start = time.perf_counter()
        with telemetry.collect() as run:
            try:
                out = _dispatch(config, item)
                status, error = "ok", None
            except Exception as exc:  # infrastructure or code failure: retried, then recorded
                out, status = {"answer": "", "detail": {}}, "error"
                error = f"{type(exc).__name__}: {exc}"[:2000]
                record["traceback"] = traceback.format_exc()[-4000:]
        seconds = time.perf_counter() - start
        all_calls.extend(run.calls)
        if status != "ok":
            record["failed_attempts"].append({"attempt": attempt, "error": error, "seconds": seconds,
                                              "calls": run.calls, "tool_calls": len(run.tools)})
        record.update({
            "status": status, "error": error, "started_at": started_at, "seconds": seconds,
            "answer": out["answer"], "detail": out["detail"],
            "calls": run.calls, "tools": run.tools, "nodes": run.nodes,
            "usage": usage(run.calls),                 # the attempt that produced the answer
            "usage_all_attempts": usage(all_calls),    # everything spent on this trial, incl. failed attempts
        })
        if status == "ok":
            break
    return record


def _dispatch(config: dict, item) -> dict:
    system = config["system"]
    if system == "standalone":
        return systems.run_standalone(item.question, item.as_of)
    if system == "single_agent":
        return systems.run_single_agent(item.question, item.as_of)
    if system == "pipeline":
        graph = None
        if config.get("graph"):  # an offline variant: a fresh graph from evals/variants.py for every trial
            from evals.variants import resolve
            graph = resolve(config["graph"])()
        return systems.run_pipeline(item.question, item.as_of, graph=graph)
    if system == "specialist":
        if not item.spec.get("agent"):
            raise ValueError(f"{item.id} has no `agent`; use evals/specialists_v1.yaml with config S")
        return systems.run_specialist(item.spec["agent"], item.question, item.tickers, item.as_of)
    raise ValueError(f"unknown system {system}")


def usage(calls: list[dict]) -> dict:
    """Totals over every model call in the run. A total is None if any call lacked that field."""
    def total(field):
        values = [c.get(field) for c in calls if not c.get("error")]
        return sum(values) if values and all(v is not None for v in values) else (0 if not values else None)

    inp, out = total("input_tokens"), total("output_tokens")
    return {
        "model_calls": len(calls),
        "failed_model_calls": sum(1 for c in calls if c.get("error")),
        "input_tokens": inp, "output_tokens": out,
        "cached_tokens": total("cached_tokens"), "reasoning_tokens": total("reasoning_tokens"),
        "total_tokens": None if inp is None or out is None else inp + out,
        "cost_usd": cost(calls),
        "by_component": _by_component(calls),
    }


def _by_component(calls):
    out: dict[str, dict] = {}
    for c in calls:
        slot = out.setdefault(c.get("component") or "unknown", {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})
        slot["calls"] += 1
        slot["seconds"] += c.get("seconds") or 0.0
        for field in ("input_tokens", "output_tokens"):
            slot[field] = None if slot[field] is None or c.get(field) is None else slot[field] + c[field]
    return out


def cost(calls: list[dict]) -> float | None:
    """Dollar cost from evals/prices.yaml. None (not 0) when any model's price is unknown."""
    prices = (yaml.safe_load(PRICES.read_text()) or {}).get("models", {}) if PRICES.is_file() else {}
    total = 0.0
    for c in calls:
        if c.get("error"):
            continue
        p = prices.get(c.get("model")) or {}
        if p.get("input_per_m") is None or p.get("output_per_m") is None or c.get("input_tokens") is None:
            return None
        cached = c.get("cached_tokens") or 0
        cached_price = p.get("cached_input_per_m", p["input_per_m"])
        total += ((c["input_tokens"] - cached) * p["input_per_m"] + cached * cached_price
                  + (c.get("output_tokens") or 0) * p["output_per_m"]) / 1e6
    return total


# ---------------------------------------------------------------- bookkeeping

def meta(out_dir: Path, configs: list[str], trials: int, path: Path) -> dict:
    path = Path(path).resolve()
    sha = _git("rev-parse", "HEAD")
    info = {
        "created": datetime.now(timezone.utc).isoformat(),
        "git_commit": sha, "git_dirty": bool(_git("status", "--porcelain")),
        "dataset": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), "dataset_hash": dataset.dataset_hash(path),
        "snapshots": oracle.snapshot_hashes(), "prompts": systems.prompt_hashes(),
        "default_model": loop.OPENAI_MODEL,
        "model_overrides": {k: v for k, v in os.environ.items() if k.endswith(("_MODEL", "_BASE_URL", "_API_KEY_ENV"))
                            and not k.startswith("OPENAI")},
        "configs": {c: CONFIGS[c] for c in configs}, "trials": trials, "retries": RETRIES,
        "seed": None, "notes": "Model temperature/seed are not set by the system; reasoning_effort=none for OpenAI.",
    }
    existing = out_dir / "meta.json"
    if existing.is_file():
        old = json.loads(existing.read_text())
        if old.get("git_commit") != sha or old.get("dataset_hash") != info["dataset_hash"]:
            raise SystemExit(f"{out_dir} was started on another commit or dataset version. Use a new --out directory "
                             "so results from different code are never mixed.")
    existing.write_text(json.dumps(info, indent=1, default=str))
    return info


def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ""


def done_keys(path: Path) -> set[tuple]:
    """Trials already finished successfully. Failed or errored trials are run again on resume;
    the newer record supersedes the older one when grading (latest record per key wins)."""
    if not path.is_file():
        return set()
    keys = set()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        if row.get("status") == "ok":
            keys.add((row["config"], row["item_id"], row["trial"]))
    return keys


@contextmanager
def single_writer(out_dir: Path):
    """Refuse to start if another runner is writing to the same folder."""
    lock = out_dir / ".lock"
    if lock.exists():
        pid = lock.read_text().strip()
        try:
            os.kill(int(pid), 0)
            raise SystemExit(f"Another run (pid {pid}) is writing to {out_dir}. Wait for it or use another --out.")
        except (ValueError, ProcessLookupError, PermissionError):
            pass  # stale lock from a stopped run
    lock.write_text(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


@contextmanager
def config_env(config_id: str):
    """Apply one configuration process-wide: its environment and, for C5, the revision cap.
    The runner executes configurations one at a time, so concurrent trials share the same settings."""
    from agent.graph import validator as validator_module

    config = CONFIGS[config_id]
    missing = [k for k in config.get("requires_env", []) if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"{config_id} needs {', '.join(missing)} in .env (see evals/configs.py).")
    saved = {k: os.environ.get(k) for k in config["env"]}
    os.environ.update(config["env"])
    original_cap = validator_module.MAX_REVISIONS
    if config.get("max_revisions") is not None:
        validator_module.MAX_REVISIONS = config["max_revisions"]
    try:
        yield
    finally:
        validator_module.MAX_REVISIONS = original_cap
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------- main

class Budget:
    """Spend limits for one invocation: stop starting new runs once tokens or dollars reach the cap.
    Runs already in flight finish and are saved (their tokens count). Dollars need prices in evals/prices.yaml."""

    def __init__(self, max_tokens: int | None = None, max_cost: float | None = None):
        self.max_tokens, self.max_cost = max_tokens, max_cost
        self.tokens, self.cost, self.cost_known = 0, 0.0, True
        if max_cost is not None and cost([{"model": loop.OPENAI_MODEL, "input_tokens": 1, "output_tokens": 1}]) is None:
            raise SystemExit("--max-cost needs prices in evals/prices.yaml; use --max-tokens instead, or fill the prices.")

    def add(self, record: dict) -> None:
        u = record.get("usage_all_attempts") or record["usage"]
        self.tokens += u.get("total_tokens") or 0
        c = u.get("cost_usd")
        if c is None:
            self.cost_known = False
        else:
            self.cost += c

    def exhausted(self) -> str | None:
        if self.max_tokens is not None and self.tokens >= self.max_tokens:
            return f"token budget reached ({self.tokens:,} >= {self.max_tokens:,})"
        if self.max_cost is not None and self.cost >= self.max_cost:
            return f"cost budget reached (${self.cost:.2f} >= ${self.max_cost:.2f})"
        return None


def execute(configs, items, trials, out_dir: Path, concurrency: int, timeout: float, budget: Budget | None = None) -> Path:
    """Runs are never abandoned mid-flight (a running thread cannot be killed safely, and its tokens
    would go unrecorded). A run longer than `timeout` seconds is kept and flagged over_timeout.
    New runs are submitted only while the budget allows; at most `concurrency` are in flight."""
    from concurrent.futures import FIRST_COMPLETED, wait

    budget = budget or Budget()
    out_dir.mkdir(parents=True, exist_ok=True)
    runs_path = out_dir / "runs.jsonl"
    with single_writer(out_dir):
        finished = done_keys(runs_path)
        for config_id in configs:  # one configuration at a time: configs change process-wide settings
            todo = [(item, t) for item in items for t in range(1, trials + 1) if (config_id, item.id, t) not in finished]
            print(f"[{config_id}] {len(todo)} runs to do ({len(items) * trials - len(todo)} already done)", flush=True)
            if not todo:
                continue
            stop = None
            with config_env(config_id), ThreadPoolExecutor(max_workers=concurrency) as pool:
                pending, queue, done_n = {}, list(todo), 0
                while queue or pending:
                    while queue and len(pending) < concurrency and not (stop := budget.exhausted()):
                        item, t = queue.pop(0)
                        pending[pool.submit(run_one, config_id, item, t)] = (item, t)
                    if not pending:
                        break
                    finished_now, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in finished_now:
                        item, t = pending.pop(future)
                        record = future.result()
                        record["over_timeout"] = record["seconds"] > timeout
                        budget.add(record)
                        done_n += 1
                        with _write_lock, runs_path.open("a") as f:
                            f.write(json.dumps(record, default=str) + "\n")
                        print(f"  [{config_id}] {done_n}/{len(todo)} {item.id} t{t}: {record['status']} "
                              f"{record['seconds']:.1f}s tokens={record['usage_all_attempts']['total_tokens']}", flush=True)
            if stop:
                print(f"STOPPED: {stop}. {len(queue)} runs of {config_id} not started. Re-run the same command to resume.",
                      flush=True)
                break
    return runs_path


def projection(runs_path: Path, configs, n_items: int, trials: int) -> str:
    rows = [json.loads(l) for l in runs_path.read_text().splitlines()]
    lines = [f"Projection for {n_items} items x {trials} trials per configuration:"]
    for c in configs:
        mine = [r for r in rows if r["config"] == c and r["status"] == "ok"]
        if not mine:
            lines.append(f"  {c}: no successful pilot runs")
            continue
        tok = [r["usage"]["total_tokens"] for r in mine if r["usage"]["total_tokens"] is not None]
        cst = [r["usage"]["cost_usd"] for r in mine]
        sec = [r["seconds"] for r in mine]
        runs = n_items * trials
        avg_tok = sum(tok) / len(tok) if tok else None
        avg_cost = sum(cst) / len(cst) if all(x is not None for x in cst) else None
        lines.append(
            f"  {c}: {runs} runs, ~{(avg_tok or 0) * runs / 1e6:.2f}M tokens, "
            f"cost {'$%.2f' % (avg_cost * runs) if avg_cost is not None else 'unknown (fill evals/prices.yaml)'}, "
            f"~{sum(sec) / len(sec) * runs / 60:.0f} min sequential")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--configs", nargs="*", default=PRIMARY, choices=sorted(CONFIGS))
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--items", nargs="*", default=None, help="item ids (B01-p1) or base ids (B01); default all")
    parser.add_argument("--dataset", type=Path, default=dataset.DEFAULT)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=600.0, help="runs longer than this are flagged over_timeout (never dropped)")
    parser.add_argument("--pilot", action="store_true", help="5 items x 1 trial, then project the cost of a full run")
    parser.add_argument("--project-trials", type=int, default=5, help="trials assumed in the pilot projection")
    parser.add_argument("--dry-run", action="store_true", help="scripted fake answers, no API calls: checks the harness only")
    parser.add_argument("--max-tokens", type=int, default=None, help="stop starting new runs after this many tokens (this invocation)")
    parser.add_argument("--max-cost", type=float, default=None, help="stop starting new runs after this many dollars (needs prices.yaml)")
    args = parser.parse_args()

    loop._load_env()
    if args.dry_run:
        from evals.fake import fake_dispatch
        global _dispatch
        _dispatch = fake_dispatch
    elif not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not set (put it in .env).")
    prefix = "dryrun-" if args.dry_run else ("pilot-" if args.pilot else "run-")
    out_dir = args.out or RESULTS / (prefix + datetime.now().strftime("%Y%m%d-%H%M"))
    args.dataset = args.dataset.resolve()
    pilot_ids = PILOT_ITEMS if args.dataset == dataset.DEFAULT.resolve() else None
    items = dataset.load(args.dataset, ids=(pilot_ids if args.pilot else args.items))
    trials = 1 if args.pilot else args.trials
    out_dir.mkdir(parents=True, exist_ok=True)
    meta(out_dir, args.configs, trials, args.dataset)
    budget = Budget(args.max_tokens, args.max_cost)
    runs_path = execute(args.configs, items, trials, out_dir, args.concurrency, args.timeout, budget)
    print(f"\nSaved to {runs_path}")
    if args.pilot:
        print(projection(runs_path, args.configs, len(dataset.load(args.dataset, resolve=False)), args.project_trials))
    print(f"Next: python -m evals.grade {out_dir}  then  python -m evals.report {out_dir}")


if __name__ == "__main__":
    main()
