"""Generate answers: dataset items x configurations x trials. Grading is a separate step (evals.grade).

    python -m evals.run --pilot                                  # 7 representative items x A, B, C1, 1 trial + projection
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
from evals import dataset, oracle, settings, systems
from evals.budget import Budget, add_arguments as add_budget_arguments
from evals.configs import CONFIGS, PRIMARY

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evals" / "results"
PRICES = ROOT / "evals" / "prices.yaml"
RETRIES = 2
# Representative pilot: one item per complexity class the main runs cover (B11 refusal shares B10's class and
# is the cheapest, so B10 stands for both). 7 items x A, B, C1 x 1 trial = 21 runs.
PILOT_ITEMS = ["B01-p1",   # simple_fact
               "B06-p1",   # single_domain_calc (quant)
               "B03-p1",   # qualitative (filing search, judged)
               "B07-p1",   # multi_domain_dependent (EPS -> P/E)
               "B08-p1",   # multi_domain_independent (3 agents)
               "B09-p1",   # multi_domain_synthesis (judged)
               "B10-p1"]   # ambiguous_or_unsupported (clarify)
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
    if system == "standalone_data":
        from evals.context import build
        return systems.run_standalone_data(item.question, item.as_of, build(item))
    if system == "single_agent":
        return systems.run_single_agent(item.question, item.as_of, number_filter=config.get("number_filter", False))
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
        model = c.get("model") or ""
        # the API may report a dated snapshot (gpt-5.6-luna-20260709): fall back to the longest matching price key
        p = prices.get(model) or next((prices[k] for k in sorted(prices, key=len, reverse=True)
                                       if model.startswith(k)), {})
        if p.get("input_per_m") is None or p.get("output_per_m") is None or c.get("input_tokens") is None:
            return None
        cached = c.get("cached_tokens") or 0
        cached_price = p.get("cached_input_per_m", p["input_per_m"])
        total += ((c["input_tokens"] - cached) * p["input_per_m"] + cached * cached_price
                  + (c.get("output_tokens") or 0) * p["output_per_m"]) / 1e6
    return total


# ---------------------------------------------------------------- bookkeeping

def meta(out_dir: Path, configs: list[str], trials: int, path: Path, dry_run: bool = False) -> dict:
    path = Path(path).resolve()
    sha = _git("rev-parse", "HEAD")
    info = {
        "created": datetime.now(timezone.utc).isoformat(),
        "git_commit": sha, "git_dirty": bool(_git("status", "--porcelain", "--", ".", ":(exclude)evals/results")),  # result folders are outputs
        "dataset": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), "dataset_hash": dataset.dataset_hash(path),
        "snapshots": oracle.snapshot_hashes(), "prompts": systems.prompt_hashes(),
        "oracle_hash": _file_hash(ROOT / "evals" / "oracle.py"),  # expected values are computed at load time
        "default_model": loop.OPENAI_MODEL,
        "model_overrides": {k: v for k, v in os.environ.items() if k.endswith(("_MODEL", "_BASE_URL", "_API_KEY_ENV"))
                            and not k.startswith("OPENAI")},
        # What each component actually used (model, endpoint, reasoning effort); C3/J1 overrides show here.
        "reasoning_effort": os.environ.get("OPENAI_REASONING_EFFORT") or loop.effective_reasoning_effort(),
        "components": settings.describe(),
        "configs": {c: CONFIGS[c] for c in configs}, "trials": trials, "retries": RETRIES,
        "dry_run": dry_run,   # scripted fake answers: never mixed with paid results (checked on resume, judge, report)
        "seed": None, "notes": ("Model temperature/seed are not set by the system; reasoning effort is one value for "
                                "every component (see reasoning_effort and components). Commit this folder "
                                "(runs.jsonl, graded.jsonl, meta.json) with any result you report."),
    }
    existing = out_dir / "meta.json"
    if existing.is_file():
        old = json.loads(existing.read_text())
        if bool(old.get("dry_run")) != dry_run:
            raise SystemExit(f"{out_dir} holds {'dry-run' if old.get('dry_run') else 'paid'} results; a "
                             f"{'dry' if dry_run else 'paid'} run may not write there. Use another --out.")
        if old.get("reasoning_effort", "none") != info["reasoning_effort"]:
            raise SystemExit(f"{out_dir} was started with reasoning effort {old.get('reasoning_effort', 'none')}; "
                             "use a new --out directory for another effort.")
        if old.get("dataset_hash") != info["dataset_hash"]:
            raise SystemExit(f"{out_dir} was started on another dataset version. Use a new --out directory.")
        if old.get("git_commit") != sha:
            known = bool(old.get("git_commit")) and _git("cat-file", "-t", old["git_commit"]) == "commit"
            changed = _git("diff", "--name-only", old["git_commit"], sha).split() if known else []
            touching = [f for f in changed if not _orchestration_only(f)]
            if not known or touching:
                raise SystemExit(f"{out_dir} was started on commit {old.get('git_commit', '?')[:7]}; files that can change "
                                 f"answers differ since ({', '.join(touching[:5]) or 'unknown'}). Use a new --out "
                                 "directory so results from different code are never mixed.")
            # Only the orchestration (budget/rounds script, this runner's bookkeeping, docs, tests) changed: the
            # answering code is identical, so the folder keeps its original commit and records the resume.
            info["git_commit"] = old["git_commit"]
            info["resumed_on"] = sorted(set(old.get("resumed_on", [])) | {sha})
            info["created"] = old.get("created", info["created"])
    existing.write_text(json.dumps(info, indent=1, default=str))
    return info


# Files that schedule or document runs but never change an answer: a folder may resume across commits that
# touch only these (checked with git diff against the folder's original commit).
ORCHESTRATION = ("evals/final_budget.py", "evals/final_plan.sh", "evals/run.py", "evals/findings/", "evals/final/",
                 "evals/CHANGELOG.md", "evals/IMPLEMENTATION_STATUS.md", "tests/", "README.md")


def _orchestration_only(path: str) -> bool:
    return any(path == o or (o.endswith("/") and path.startswith(o)) for o in ORCHESTRATION)


def _file_hash(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else ""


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

_DEADLINE: float | None = None  # --stop-after: no new runs after this time.monotonic() value


def _past_deadline() -> str | None:
    if _DEADLINE is not None and time.monotonic() > _DEADLINE:
        return "the --stop-after time was reached (runs in flight finished)"
    return None


def execute(configs, items, trials, out_dir: Path, concurrency: int, timeout: float, budget: Budget | None = None) -> Path:
    """Runs are never abandoned mid-flight (a running thread cannot be killed safely, and its tokens
    would go unrecorded). A run longer than `timeout` seconds is kept and flagged over_timeout.
    New runs are submitted only while the budget allows; at most `concurrency` are in flight."""
    from concurrent.futures import FIRST_COMPLETED, wait

    budget = budget or Budget(ledger=None)
    metered = budget.meter in telemetry._meters  # installed: it already counts every call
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
                    while queue and len(pending) < concurrency and not (stop := budget.exhausted() or _past_deadline()):
                        item, t = queue.pop(0)
                        pending[pool.submit(run_one, config_id, item, t)] = (item, t)
                    if not pending:
                        break
                    finished_now, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in finished_now:
                        item, t = pending.pop(future)
                        record = future.result()
                        record["over_timeout"] = record["seconds"] > timeout
                        if not metered:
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


def projection(runs_path: Path, configs, items_full: list, trials: int, items_reduced: list | None = None) -> str:
    """Cost of a planned run from the pilot, by complexity class (a pilot item stands for every item of its class).
    Uses usage_all_attempts (failed attempts included). Classes with no pilot run fall back to the config average."""
    rows = [json.loads(l) for l in runs_path.read_text().splitlines()]
    by_item = {i.id: i.complexity for i in items_full}
    plans = [("full dataset", items_full)] + ([("one formulation per base question", items_reduced)] if items_reduced else [])
    lines = []
    for label, plan in plans:
        lines.append(f"Projection, {label}: {len(plan)} items x {trials} trials per configuration")
        for c in configs:
            mine = [r for r in rows if r["config"] == c]
            if not mine:
                lines.append(f"  {c}: no pilot runs")
                continue
            per_class: dict[str, list] = {}
            for r in mine:
                per_class.setdefault(by_item.get(r["item_id"], "?"), []).append(r)

            def avg(rs, key):
                vals = [(r.get("usage_all_attempts") or r["usage"]).get(key) for r in rs]
                return sum(vals) / len(vals) if vals and all(v is not None for v in vals) else None

            tok = cst = sec = 0.0
            cost_known, fallback = True, set()
            for item in plan:
                rs = per_class.get(item.complexity) or mine
                if item.complexity not in per_class:
                    fallback.add(item.complexity)
                t, k = avg(rs, "total_tokens"), avg(rs, "cost_usd")
                tok += (t or 0) * trials
                sec += sum(r["seconds"] for r in rs) / len(rs) * trials
                if k is None:
                    cost_known = False
                else:
                    cst += k * trials
            failed = sum(1 for r in mine if r["status"] != "ok")
            lines.append(f"  {c}: {len(plan) * trials} runs, ~{tok / 1e6:.2f}M tokens, "
                         f"cost {'$%.2f' % cst if cost_known else 'unknown (fill evals/prices.yaml)'}, "
                         f"~{sec / 60:.0f} min sequential"
                         + (f"; {failed} pilot runs failed (their tokens are included)" if failed else "")
                         + (f"; no pilot item for {sorted(fallback)} (config average used)" if fallback else ""))
    return "\n".join(lines)


def one_formulation(items: list) -> list:
    """The first formulation (paraphrase) of every base question: 11 items for dataset_v2."""
    seen, out = set(), []
    for item in items:
        if item.base_id not in seen:
            seen.add(item.base_id)
            out.append(item)
    return out


def filter_items(items: list, where: list[str]) -> list:
    """--where FIELD=VALUE filters on the question entry (dataset v3 fields: source, category, agent, disposition)."""
    for cond in where:
        field, _, value = cond.partition("=")
        if value == "*":
            items = [i for i in items if i.spec.get(field) not in (None, "", [])]
        else:
            items = [i for i in items if str(i.spec.get(field)) == value]
    return items


def stratified_sample(items: list, n: int, seed: int = 11) -> list:
    """n items, allocated to categories in proportion to their size (at least one each), drawn with a fixed seed."""
    import random
    if n >= len(items):
        return items
    groups: dict[str, list] = {}
    for item in items:
        groups.setdefault(item.spec.get("category", "?"), []).append(item)
    rng = random.Random(seed)
    quota = {k: max(1, round(n * len(v) / len(items))) for k, v in groups.items()}
    while sum(quota.values()) > n:  # trim the largest quotas first
        k = max(quota, key=lambda c: (quota[c], c))
        quota[k] -= 1
    picked = []
    for k in sorted(groups):
        picked += rng.sample(groups[k], min(quota[k], len(groups[k])))
    order = {id(i): pos for pos, i in enumerate(items)}
    return sorted(picked, key=lambda i: order[id(i)])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--configs", nargs="*", default=PRIMARY, choices=sorted(CONFIGS))
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--items", nargs="*", default=None, help="item ids (B01-p1) or base ids (B01); default all")
    parser.add_argument("--dataset", type=Path, default=dataset.DEFAULT)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=600.0, help="runs longer than this are flagged over_timeout (never dropped)")
    parser.add_argument("--pilot", action="store_true", help="7 representative items x 1 trial, then project the cost")
    parser.add_argument("--project-trials", type=int, default=3, help="trials assumed in the pilot projection")
    parser.add_argument("--one-formulation", action="store_true", help="only the first formulation of each base question")
    parser.add_argument("--dry-run", action="store_true", help="scripted fake answers, no API calls: checks the harness only")
    parser.add_argument("--where", nargs="*", default=[], metavar="FIELD=VALUE",
                        help="keep items whose question entry has FIELD equal to VALUE (e.g. source=trading agent=quant); "
                             "FIELD=* keeps items where the field is set")
    parser.add_argument("--sample", type=int, default=None,
                        help="a stratified random sample of this many items (by category, at least one per category)")
    parser.add_argument("--seed", type=int, default=11, help="seed for --sample")
    parser.add_argument("--stop-after", type=float, default=None,
                        help="seconds after which no new run starts (runs in flight finish); repeat the command to resume")
    add_budget_arguments(parser)
    settings.add_argument(parser)
    args = parser.parse_args()

    loop._load_env()
    settings.apply(args.reasoning_effort)
    if args.stop_after:
        global _DEADLINE
        _DEADLINE = time.monotonic() + args.stop_after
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
    if args.one_formulation:
        items = one_formulation(items)
    items = filter_items(items, args.where)
    if any(CONFIGS[c]["system"] == "specialist" for c in args.configs):
        kept = [i for i in items if i.spec.get("agent")]
        if len(kept) < len(items):
            print(f"config S: kept the {len(kept)} items owned by one specialist (of {len(items)})")
        items = kept
    if args.sample:
        items = stratified_sample(items, args.sample, args.seed)
    if not items:
        raise SystemExit("no items selected")
    trials = 1 if args.pilot else args.trials
    out_dir.mkdir(parents=True, exist_ok=True)
    meta(out_dir, args.configs, trials, args.dataset, dry_run=args.dry_run)
    budget = Budget(args.max_tokens, args.max_cost, args.max_total_tokens, args.max_total_cost,
                    label=f"run {out_dir.name} {' '.join(args.configs)}", dry_run=args.dry_run)
    with budget.install(hard=False):  # soft stop: no new runs once a limit is reached; runs in flight finish
        runs_path = execute(args.configs, items, trials, out_dir, args.concurrency, args.timeout, budget)
    print(f"\nSaved to {runs_path}\n{budget.describe()}")
    if args.pilot:
        full = dataset.load(args.dataset, resolve=False)
        print(projection(runs_path, args.configs, full, args.project_trials, one_formulation(full)))
    print(f"Next: python -m evals.grade {out_dir}  then  python -m evals.report {out_dir}")


if __name__ == "__main__":
    main()
