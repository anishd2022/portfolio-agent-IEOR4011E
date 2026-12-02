"""Progress of a run folder, safe to call while the run is going.

    python -m evals.status evals/results/prelim              # one snapshot
    watch -n 20 python -m evals.status evals/results/prelim  # refresh every 20 s (Ctrl+C to stop watching)
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from evals.run import cost


def status(run_dir: Path) -> str:
    meta = json.loads((run_dir / "meta.json").read_text()) if (run_dir / "meta.json").is_file() else {}
    lines = [f"{run_dir}  commit {str(meta.get('git_commit', ''))[:8]}  trials/item {meta.get('trials')}  "
             f"running: {'yes' if (run_dir / '.lock').exists() else 'no'}"
             + ("  DRY RUN (fake answers)" if meta.get("dry_run") else "")]
    path = run_dir / "runs.jsonl"
    if not path.is_file():
        return "\n".join(lines + ["no runs saved yet"])
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    latest = {}
    for r in rows:
        latest[(r["config"], r["item_id"], r["trial"])] = r
    by_config = defaultdict(list)
    for r in latest.values():
        by_config[r["config"]].append(r)
    all_calls = [c for r in rows for c in _calls(r)]
    tokens = sum((r.get("usage_all_attempts") or r["usage"]).get("total_tokens") or 0 for r in rows)
    spend = cost(all_calls)
    for config, mine in sorted(by_config.items()):
        st = Counter(r["status"] for r in mine)
        secs = [r["seconds"] for r in mine if r["status"] == "ok"]
        lines.append(f"  {config:3s} trials {len(mine):4d}  ok {st.get('ok', 0):4d}  error {st.get('error', 0):3d}  "
                     f"mean {sum(secs) / len(secs) if secs else 0:6.1f}s  over-timeout {sum(1 for r in mine if r.get('over_timeout'))}")
    lines.append(f"  records {len(rows)} (incl. superseded retries)  tokens so far {tokens:,}  "
                 f"spend so far {'$%.2f' % spend if spend is not None else 'unknown (fill evals/prices.yaml)'}")
    last = rows[-1]
    lines.append(f"  last: {last['config']} {last['item_id']} t{last['trial']} {last['status']} {last['seconds']:.1f}s"
                 + (f"  error: {last['error'][:120]}" if last.get("error") else ""))
    return "\n".join(lines)


def _calls(record: dict) -> list[dict]:
    """Every model call of every attempt, once (an errored record's final attempt is already in failed_attempts)."""
    calls = list(record.get("calls") or []) if record.get("status") == "ok" else []
    for failed in record.get("failed_attempts") or []:
        calls.extend(failed.get("calls") or [])
    return calls


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    print(status(parser.parse_args().run_dir))


if __name__ == "__main__":
    main()
