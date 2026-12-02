"""Generate answers: dataset items x configurations x trials. Grading is a separate step (evals.grade).

    python -m evals.run --pilot                                  # 5 items x A, B, C1, 1 trial + cost projection
    python -m evals.run --configs A B C1 --trials 3              # preliminary run (all 33 items)
    python -m evals.run --configs A B C1 --trials 5 --out evals/results/stage3
    python -m evals.run --out <same dir> ...                      # resumes: finished runs are skipped

Each run is one JSON line in <out>/runs.jsonl with the answer, the system's intermediate outputs,
every model call (tokens, latency, component) and every tool call. <out>/meta.json pins the code
commit, dataset hash, data snapshot hashes, prompt hashes and models. Every trial starts from fresh
state. A run that raises (API error, timeout) is retried up to RETRIES times; if it still fails it is
saved with status "error" or "timeout" and counted as operationally incomplete, not as a wrong answer.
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
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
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
    config = CONFIGS[config_id]
    record = {
        "run_id": uuid.uuid4().hex[:12], "config": config_id, "system": config["system"],
        "item_id": item.id, "base_id": item.base_id, "trial": trial, "question": item.question,
        "as_of": item.as_of, "attempts": 0, "status": None, "error": None,
    }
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
        record.update({
            "status": status, "error": error, "started_at": started_at, "seconds": seconds,
            "answer": out["answer"], "detail": out["detail"],
            "calls": run.calls, "tools": run.tools, "nodes": run.nodes,
            "usage": usage(run.calls),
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
        return systems.run_pipeline(item.question, item.as_of, max_revisions=config.get("max_revisions"))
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
    sha = _git("rev-parse", "HEAD")
    info = {
        "created": datetime.now(timezone.utc).isoformat(),
        "git_commit": sha, "git_dirty": bool(_git("status", "--porcelain")),
        "dataset": str(path.relative_to(ROOT)), "dataset_hash": dataset.dataset_hash(path),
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
    if not path.is_file():
        return set()
    keys = set()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        keys.add((row["config"], row["item_id"], row["trial"]))
    return keys


@contextmanager
def config_env(config_id: str):
    config = CONFIGS[config_id]
    missing = [k for k in config.get("requires_env", []) if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"{config_id} needs {', '.join(missing)} in .env (see evals/configs.py).")
    saved = {k: os.environ.get(k) for k in config["env"]}
    os.environ.update(config["env"])
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------- main

def execute(configs, items, trials, out_dir: Path, concurrency: int, timeout: float) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    runs_path = out_dir / "runs.jsonl"
    finished = done_keys(runs_path)
    for config_id in configs:  # one configuration at a time: configs change process-wide settings
        todo = [(item, t) for item in items for t in range(1, trials + 1) if (config_id, item.id, t) not in finished]
        print(f"[{config_id}] {len(todo)} runs to do ({len(items) * trials - len(todo)} already saved)", flush=True)
        if not todo:
            continue
        with config_env(config_id), ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [(item, t, pool.submit(run_one, config_id, item, t)) for item, t in todo]
            for i, (item, t, future) in enumerate(futures, 1):
                try:
                    record = future.result(timeout=timeout)
                except FutureTimeout:
                    record = {"run_id": uuid.uuid4().hex[:12], "config": config_id, "system": CONFIGS[config_id]["system"],
                              "item_id": item.id, "base_id": item.base_id, "trial": t, "question": item.question,
                              "as_of": item.as_of, "status": "timeout", "error": f"no result after {timeout}s",
                              "answer": "", "detail": {}, "calls": [], "tools": [], "nodes": [],
                              "usage": usage([]), "seconds": timeout, "attempts": 1}
                with _write_lock, runs_path.open("a") as f:
                    f.write(json.dumps(record, default=str) + "\n")
                print(f"  [{config_id}] {i}/{len(futures)} {item.id} t{t}: {record['status']} "
                      f"{record['seconds']:.1f}s tokens={record['usage']['total_tokens']}", flush=True)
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
    parser.add_argument("--timeout", type=float, default=600.0, help="seconds per run before it is saved as a timeout")
    parser.add_argument("--pilot", action="store_true", help="5 items x 1 trial, then project the cost of a full run")
    parser.add_argument("--project-trials", type=int, default=5, help="trials assumed in the pilot projection")
    parser.add_argument("--dry-run", action="store_true", help="scripted fake answers, no API calls: checks the harness only")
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
    items = dataset.load(args.dataset, ids=PILOT_ITEMS if args.pilot else args.items)
    trials = 1 if args.pilot else args.trials
    out_dir.mkdir(parents=True, exist_ok=True)
    meta(out_dir, args.configs, trials, args.dataset)
    runs_path = execute(args.configs, items, trials, out_dir, args.concurrency, args.timeout)
    print(f"\nSaved to {runs_path}")
    if args.pilot:
        print(projection(runs_path, args.configs, len(dataset.load(args.dataset, resolve=False)), args.project_trials))
    print(f"Next: python -m evals.grade {out_dir}  then  python -m evals.report {out_dir}")


if __name__ == "__main__":
    main()
