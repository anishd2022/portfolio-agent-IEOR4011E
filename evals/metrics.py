"""Metrics over graded runs.

pass@k and pass^k use the course formulas per question (n trials, c successes):
    pass@k = 1 - C(n-c, k) / C(n, k)      capability: at least one of k attempts succeeds
    pass^k = C(c, k) / C(n, k)            reliability: all k attempts succeed
computed only for k <= n, then averaged over questions (never pooled into one question).

Uncertainty: bootstrap that resamples base questions (paraphrases of one task are not independent).
Missing measurements stay None and are excluded from means, never counted as 0.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from statistics import mean, median


def pass_at_k(n: int, c: int, k: int) -> float | None:
    if k > n or n == 0:
        return None
    if n - c < k:
        return 1.0
    return 1 - math.comb(n - c, k) / math.comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float | None:
    if k > n or n == 0:
        return None
    return math.comb(c, k) / math.comb(n, k)


def _avg(values):
    values = [v for v in values if v is not None]
    return mean(values) if values else None


def per_item(rows: list[dict], end_to_end: bool = False, field: str = "success") -> dict[tuple, dict]:
    """rows: graded runs. Groups by (config, item_id).

    Conditional (default): only operational runs are trials (an API failure is not a wrong answer).
    End-to-end: every attempted run is a trial and an infrastructure failure counts as a failure (what a user sees).
    field: success (factual) or strict_success (factual and source-compliant)."""
    groups: dict[tuple, dict] = {}
    for row in rows:
        key = (row["config"], row["item_id"])
        g = groups.setdefault(key, {"config": row["config"], "item_id": row["item_id"], "base_id": row["base_id"],
                                    "complexity": row["complexity"], "grading": row["grading"],
                                    "n": 0, "c": 0, "attempted": 0})
        g["attempted"] += 1
        operational = bool(row["grade"].get("operational"))
        if operational or end_to_end:
            g["n"] += 1
            g["c"] += int(operational and bool(row["grade"].get(field, row["grade"]["success"])))
    return groups


def pass_table(groups: dict, ks=(1, 2, 3, 5, 10)) -> dict[str, dict]:
    """Mean pass@k and pass^k over items, per config, for every k all items can support."""
    by_config: dict[str, list[dict]] = defaultdict(list)
    for g in groups.values():
        by_config[g["config"]].append(g)
    out = {}
    for config, items in by_config.items():
        n_min = min((g["n"] for g in items), default=0)
        row = {"items": len(items), "trials_min": n_min}
        for k in ks:
            if k <= n_min:
                row[f"pass@{k}"] = _avg(pass_at_k(g["n"], g["c"], k) for g in items)
                row[f"pass^{k}"] = _avg(pass_hat_k(g["n"], g["c"], k) for g in items)
        out[config] = row
    return out


def success_rate(groups: dict, config: str, filter_fn=None) -> float | None:
    rates = [g["c"] / g["n"] for g in groups.values() if g["config"] == config and g["n"] and (filter_fn is None or filter_fn(g))]
    return _avg(rates)


def bootstrap_ci(groups: dict, config: str, other: str | None = None, reps: int = 2000, seed: int = 7, filter_fn=None):
    """95% CI of the mean success rate (or of the difference config - other), resampling base questions."""
    by_base: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for g in groups.values():
        if g["n"] and (filter_fn is None or filter_fn(g)):
            by_base[g["base_id"]][g["config"]].append(g["c"] / g["n"])
    bases = [b for b, cfg in by_base.items() if config in cfg and (other is None or other in cfg)]
    if len(bases) < 2:
        return None
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        sample = [rng.choice(bases) for _ in bases]
        a = mean(mean(by_base[b][config]) for b in sample)
        stats.append(a - mean(mean(by_base[b][other]) for b in sample) if other else a)
    stats.sort()
    return stats[int(0.025 * reps)], stats[int(0.975 * reps) - 1]


def paraphrase_robustness(groups: dict) -> dict[str, dict]:
    """Per config: average variant success, average worst variant, share of tasks where every variant succeeded in every trial."""
    out = {}
    configs = {g["config"] for g in groups.values()}
    for config in configs:
        by_base: dict[str, list[float]] = defaultdict(list)
        for g in groups.values():
            if g["config"] == config and g["n"]:
                by_base[g["base_id"]].append(g["c"] / g["n"])
        if not by_base:
            continue
        out[config] = {
            "mean_variant_success": mean(mean(v) for v in by_base.values()),
            "mean_worst_variant": mean(min(v) for v in by_base.values()),
            "mean_spread": mean(max(v) - min(v) for v in by_base.values()),
            "all_variants_always_pass": mean(1.0 if min(v) == 1.0 else 0.0 for v in by_base.values()),
        }
    return out


def cost_summary(rows: list[dict], config: str, superseded: list[dict] | None = None) -> dict:
    """Cost and latency of one config, counting everything that was actually spent.

    Spend = usage_all_attempts of every graded (latest) run, operational or not, plus every superseded record
    (an earlier failed run replaced on resume). Cost and tokens per success divide that actual spend by the
    number of successes. Latency: `latency_*` is the attempt that produced the answer (operational runs);
    `user_latency_*` is what the user waited, all attempts of a run included (resumes are separate requests and
    are not added to latency, only to spend)."""
    mine = [r for r in rows if r["config"] == config]
    if not mine:
        return {}
    ops = [r for r in mine if r["grade"].get("operational")]
    sup = [s for s in superseded or [] if s["config"] == config]

    def spent(r):
        return r.get("usage_all_attempts") or r["usage"]

    spend = [spent(r) for r in mine] + [s.get("usage_all_attempts") or {} for s in sup]
    tokens = [u.get("total_tokens") for u in spend]
    costs = [u.get("cost_usd") for u in spend]
    actual_tokens = sum(tokens) if all(t is not None for t in tokens) else None
    actual_cost = sum(costs) if all(c is not None for c in costs) else None
    successes = sum(1 for r in mine if r["grade"]["success"])
    lat = sorted(r["seconds"] for r in ops)
    user_lat = sorted(r.get("seconds_all_attempts", r["seconds"]) for r in mine)

    def p95(values):
        return values[min(len(values) - 1, math.ceil(0.95 * len(values)) - 1)] if values else None

    return {
        "runs": len(mine),
        "operational_runs": len(ops),
        "superseded_records": len(sup),
        "successes": successes,
        "conditional_success": (successes / len(ops)) if ops else None,
        "end_to_end_success": successes / len(mine),
        "mean_input_tokens": _avg(r["usage"]["input_tokens"] for r in ops),
        "mean_output_tokens": _avg(r["usage"]["output_tokens"] for r in ops),
        "mean_tokens_successful_attempt": _avg(r["usage"]["total_tokens"] for r in ops),
        "mean_total_tokens": (actual_tokens / len(mine)) if actual_tokens is not None else None,  # per query, all spend
        "mean_model_calls": _avg(spent(r).get("model_calls") for r in mine),
        "mean_tool_calls": _avg(r["grade"]["trajectory"].get("tool_calls") for r in ops),
        "actual_tokens": actual_tokens,
        "actual_cost_usd": actual_cost,
        "mean_cost_usd": (actual_cost / len(mine)) if actual_cost is not None else None,
        "cost_per_success_usd": (actual_cost / successes) if (actual_cost is not None and successes) else None,
        "tokens_per_success": (actual_tokens / successes) if (actual_tokens is not None and successes) else None,
        "latency_mean_s": mean(lat) if lat else None,
        "latency_median_s": median(lat) if lat else None,
        "latency_p95_s": p95(lat),
        "user_latency_mean_s": mean(user_lat),
        "user_latency_p95_s": p95(user_lat),
    }


def incremental(base: dict, base_rate: float | None, new: dict, new_rate: float | None) -> dict:
    """New architecture vs base: extra cost, tokens and latency per additional successful answer."""
    if base_rate is None or new_rate is None or not base or not new:
        return {"status": "missing data"}
    gain = new_rate - base_rate
    out = {"success_gain_pp": 100 * gain,
           "extra_tokens": _diff(new.get("mean_total_tokens"), base.get("mean_total_tokens")),
           "extra_cost_usd": _diff(new.get("mean_cost_usd"), base.get("mean_cost_usd")),
           "extra_latency_s": _diff(new.get("user_latency_mean_s"), base.get("user_latency_mean_s")),
           "token_multiplier": _ratio(new.get("mean_total_tokens"), base.get("mean_total_tokens")),
           "cost_multiplier": _ratio(new.get("mean_cost_usd"), base.get("mean_cost_usd")),
           "latency_multiplier": _ratio(new.get("user_latency_mean_s"), base.get("user_latency_mean_s"))}
    if gain <= 0:
        out["status"] = "no improvement: per-success ratios not reported"
        return out
    out["status"] = "improvement"
    out["extra_cost_per_additional_success_usd"] = _per(out["extra_cost_usd"], gain)
    out["extra_tokens_per_additional_success"] = _per(out["extra_tokens"], gain)
    out["extra_seconds_per_additional_success"] = _per(out["extra_latency_s"], gain)
    return out


def break_even(gain: float | None, extra_cost: float | None, values=(1, 10, 100, 1000)) -> list[dict] | None:
    """Net expected benefit per query = gain x value of avoiding one wrong answer - extra cost (latency cost ignored)."""
    if gain is None or extra_cost is None:
        return None
    return [{"value_of_avoiding_error_usd": v, "net_benefit_per_query_usd": gain * v - extra_cost} for v in values]


def _diff(a, b):
    return None if a is None or b is None else a - b


def _ratio(a, b):
    return None if a is None or not b else a / b


def _per(a, gain):
    return None if a is None else a / gain
