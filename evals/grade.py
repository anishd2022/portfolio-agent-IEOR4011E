"""Grade saved runs without regenerating them.

    python -m evals.grade evals/results/<run>      -> <run>/graded.jsonl

Re-running it re-grades the same answers (e.g. after adding a judge), at no model cost.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evals import dataset
from evals.graders import grade


def grade_dir(run_dir: Path) -> Path:
    meta = json.loads((run_dir / "meta.json").read_text())
    items = {item.id: item for item in dataset.load(Path(meta["dataset"]) if Path(meta["dataset"]).is_absolute()
                                                    else dataset.ROOT_DIR / meta["dataset"])}
    out_path = run_dir / "graded.jsonl"
    latest: dict[tuple, dict] = {}
    superseded = []
    for line in (run_dir / "runs.jsonl").read_text().splitlines():
        run = json.loads(line)
        key = (run["config"], run["item_id"], run["trial"])
        if key in latest:
            superseded.append(latest[key])
        latest[key] = run  # a resumed retry supersedes the earlier failed record
    (run_dir / "superseded.json").write_text(json.dumps(
        [{"config": r["config"], "item_id": r["item_id"], "trial": r["trial"], "status": r["status"],
          "usage_all_attempts": r.get("usage_all_attempts", r["usage"])} for r in superseded], default=str))
    with out_path.open("w") as out:
        for run in latest.values():
            item = items[run["item_id"]]
            row = {
                "run_id": run["run_id"], "config": run["config"], "system": run["system"],
                "item_id": run["item_id"], "base_id": run["base_id"], "trial": run["trial"],
                "complexity": item.complexity, "agent": item.spec.get("agent"), "category": item.spec["category"], "grading": item.spec["grading"],
                "disposition": item.disposition, "status": run["status"], "seconds": run["seconds"],
                "usage": run["usage"], "usage_all_attempts": run.get("usage_all_attempts", run["usage"]),
                "over_timeout": run.get("over_timeout", False), "attempts": run.get("attempts", 1),
                "answer": run["answer"], "grade": grade(item, run),
            }
            out.write(json.dumps(row, default=str) + "\n")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    print(f"graded -> {grade_dir(args.run_dir)}")


if __name__ == "__main__":
    main()
