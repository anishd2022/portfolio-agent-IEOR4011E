"""Shared spend controls for every paid evaluation command (runs, judge, validator, bias experiments).

Two limits, both optional:
  per invocation   --max-tokens / --max-cost        spend of this command only
  cumulative       --max-total-tokens / --max-total-cost   this command plus everything already in the ledger

Every model call made while a Budget is installed is metered process-wide (agent.telemetry meters), whatever
the experiment, and appended to the spend ledger evals/results/spend_ledger.jsonl when the command ends
(one line per command: label, tokens, dollars, calls, calls with missing usage). Dry runs never touch it.

Two ways to stop:
  soft  (evals.run)  new runs are not started once a limit is reached; runs in flight finish and are saved.
  hard  (judge, validator, bias)  every model call checks the limit first and raises BudgetExceeded once it
        is reached; the experiment records the error (never a pass) and the same command resumes later.

Known gaps, stated wherever a budget is reported:
  - Overshoot. Limits are checked before work starts, so spend can exceed a limit by the work already in
    flight: up to `concurrency` runs for evals.run (concurrency x the largest run, ~0.3M tokens for a C1
    pipeline run with revisions), up to `concurrency` single calls for the hard stop.
  - Missing usage. A call whose provider reply has no token counts adds 0 tokens and is counted in
    `calls_missing_usage`; the limit then under-counts. Failed calls (no reply) are counted the same way.
  - Unknown prices. Dollar limits need evals/prices.yaml; without prices only token limits work, and the
    ledger stores cost as null (never 0).
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "evals" / "results" / "spend_ledger.jsonl"


class BudgetExceeded(RuntimeError):
    pass


def ledger_totals(path: Path = LEDGER) -> dict:
    tokens, cost, cost_known, entries = 0, 0.0, True, 0
    if Path(path).is_file():
        for line in Path(path).read_text().splitlines():
            row = json.loads(line)
            entries += 1
            tokens += row.get("tokens") or 0
            if row.get("cost_usd") is None:
                cost_known = cost_known and not row.get("tokens")
            else:
                cost += row["cost_usd"]
    return {"tokens": tokens, "cost_usd": cost if cost_known else None, "entries": entries}


class Budget:
    def __init__(self, max_tokens: int | None = None, max_cost: float | None = None,
                 max_total_tokens: int | None = None, max_total_cost: float | None = None,
                 label: str = "", ledger: Path | None = LEDGER, dry_run: bool = False):
        from evals.run import cost as price  # prices live with the runner
        self.max_tokens, self.max_cost = max_tokens, max_cost
        self.max_total_tokens, self.max_total_cost = max_total_tokens, max_total_cost
        self.label, self.ledger, self.dry_run = label, ledger, dry_run
        self.tokens, self.cost, self.cost_known = 0, 0.0, True
        self.calls, self.calls_missing_usage = 0, 0
        self._lock = threading.Lock()
        self._price = price
        self._prior = ledger_totals(ledger) if ledger and not dry_run else {"tokens": 0, "cost_usd": 0.0, "entries": 0}
        if (max_cost is not None or max_total_cost is not None) and \
                price([{"model": _default_model(), "input_tokens": 1, "output_tokens": 1}]) is None:
            raise SystemExit("A dollar limit needs prices in evals/prices.yaml; use --max-tokens instead, or fill the prices.")

    # -------------------------------------------------- metering
    def meter(self, call: dict) -> None:
        """One model call (from agent.telemetry). Failed or usage-less calls count as missing usage."""
        with self._lock:
            self.calls += 1
            if call.get("error") or call.get("input_tokens") is None or call.get("output_tokens") is None:
                self.calls_missing_usage += 1
                return
            self.tokens += call["input_tokens"] + call["output_tokens"]
            c = self._price([call])
            if c is None:
                self.cost_known = False
            else:
                self.cost += c

    def add(self, record: dict) -> None:
        """Kept for callers that add a whole run record instead of metering calls (no double counting:
        evals.run installs either the meter or this, never both)."""
        u = record.get("usage_all_attempts") or record["usage"]
        with self._lock:
            self.tokens += u.get("total_tokens") or 0
            self.calls += u.get("model_calls") or 0
            c = u.get("cost_usd")
            if c is None:
                self.cost_known = False
            else:
                self.cost += c

    # -------------------------------------------------- limits
    def exhausted(self) -> str | None:
        if self.max_tokens is not None and self.tokens >= self.max_tokens:
            return f"token budget reached ({self.tokens:,} >= {self.max_tokens:,} this invocation)"
        if self.max_cost is not None and self.cost >= self.max_cost:
            return f"cost budget reached (${self.cost:.2f} >= ${self.max_cost:.2f} this invocation)"
        if self.max_total_tokens is not None and self._prior["tokens"] + self.tokens >= self.max_total_tokens:
            return (f"cumulative token budget reached ({self._prior['tokens'] + self.tokens:,} >= "
                    f"{self.max_total_tokens:,}, ledger included)")
        if self.max_total_cost is not None:
            prior = self._prior["cost_usd"]
            if prior is None:
                return "cumulative cost unknown (ledger has unpriced spend); use --max-total-tokens"
            if prior + self.cost >= self.max_total_cost:
                return f"cumulative cost budget reached (${prior + self.cost:.2f} >= ${self.max_total_cost:.2f})"
        return None

    def guard(self) -> None:
        reason = self.exhausted()
        if reason:
            raise BudgetExceeded(reason)

    # -------------------------------------------------- lifecycle
    def install(self, hard: bool = True) -> "Budget":
        from agent import telemetry
        telemetry.add_meter(self.meter)
        if hard:
            telemetry.add_guard(self.guard)
        return self

    def close(self) -> None:
        from agent import telemetry
        telemetry.remove(self.meter)
        telemetry.remove(self.guard)
        if self.ledger and not self.dry_run and self.calls:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a") as fh:
                fh.write(json.dumps(self.summary()) + "\n")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def summary(self) -> dict:
        return {"time": datetime.now(timezone.utc).isoformat(), "label": self.label, "tokens": self.tokens,
                "cost_usd": self.cost if self.cost_known else None, "model_calls": self.calls,
                "calls_missing_usage": self.calls_missing_usage,
                "limits": {"max_tokens": self.max_tokens, "max_cost": self.max_cost,
                           "max_total_tokens": self.max_total_tokens, "max_total_cost": self.max_total_cost}}

    def describe(self) -> str:
        cost = f"${self.cost:.2f}" if self.cost_known else "unknown (no prices)"
        missing = f", {self.calls_missing_usage} calls without usage (not counted)" if self.calls_missing_usage else ""
        return f"spend this invocation: {self.tokens:,} tokens, {cost}, {self.calls} model calls{missing}"


def _default_model() -> str:
    from agent import loop
    return loop.OPENAI_MODEL


def add_arguments(parser) -> None:
    group = parser.add_argument_group("budget (evals/budget.py)")
    group.add_argument("--max-tokens", type=int, default=None, help="limit for this command")
    group.add_argument("--max-cost", type=float, default=None, help="dollar limit for this command (needs prices.yaml)")
    group.add_argument("--max-total-tokens", type=int, default=None, help="limit including the spend ledger")
    group.add_argument("--max-total-cost", type=float, default=None, help="dollar limit including the spend ledger")


def from_args(args, label: str, dry_run: bool = False) -> Budget:
    return Budget(args.max_tokens, args.max_cost, args.max_total_tokens, args.max_total_cost, label=label,
                  dry_run=dry_run)
