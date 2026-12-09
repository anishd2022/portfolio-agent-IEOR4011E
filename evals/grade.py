"""Grade saved runs without regenerating them.

    python -m evals.grade evals/results/<run>      -> <run>/graded.jsonl

Re-running it re-grades the same answers (e.g. after adding a judge), at no model cost.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evals import dataset
from evals import provenance, quality_judge
from evals.graders import GRADING_VERSION, grade


def grade_dir(run_dir: Path, judge_id: str = "J5") -> Path:
    from evals.judge import load_judgments
    judgments = load_judgments(run_dir, judge_id)
    quality = quality_judge.load(run_dir)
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
    write_superseded(run_dir, superseded)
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
                # what the user waited: every attempt of this run (failed ones included)
                "seconds_all_attempts": sum(f.get("seconds") or 0 for f in run.get("failed_attempts") or [])
                                        + (run["seconds"] if run["status"] == "ok" else 0),
                "answer": run["answer"], "grade": grade(item, run),
            }
            raw = (run.get("detail") or {}).get("raw_answer")
            if raw is not None:  # B with the number filter: the unfiltered answer is graded too (fairness fixes)
                row["raw_answer"] = raw
                row["grade_raw"] = grade(item, {**run, "answer": raw}) if raw != run["answer"] else row["grade"]
                row["number_filter"] = (run.get("detail") or {}).get("number_filter")
            g = row["grade"]
            row["grading_version"] = GRADING_VERSION
            # Score 3: provenance of every number (evals/provenance.py). Skipped for failed runs.
            row["provenance"] = (provenance.for_run(item, run, g.get("checks")) if run["status"] == "ok" else None)
            # Score 2: rubric quality (evals/quality_judge.py), PROVISIONAL until calibrated; never part of success
            q = quality.get(run["run_id"])
            row["quality"] = None if q is None else {k: q.get(k) for k in ("scores", "composite", "model",
                                                                            "version", "provisional")}
            if item.spec.get("grading") == "code+judge":
                j = judgments.get(run["run_id"])
                g["judge"] = None if j is None else {k: j.get(k) for k in ("judge_id", "model", "pass", "error",
                                                                         "required_met", "prohibited_made", "provisional")}
                if j is None or j.get("error") or j.get("pass") is None:
                    g["success_with_judge"] = None          # not judged yet: never counted as a pass
                else:
                    g["success_with_judge"] = bool(g["success"]) and bool(j["pass"])  # code checks stay authoritative
            out.write(json.dumps(row, default=str) + "\n")
    return out_path


def write_superseded(run_dir: Path, superseded: list[dict]) -> None:
    """Earlier records of a trial replaced on resume. Their spend is real and stays in the cost totals."""
    (run_dir / "superseded.json").write_text(json.dumps(
        [{"config": r["config"], "item_id": r["item_id"], "trial": r["trial"], "status": r["status"],
          "seconds": r.get("seconds"), "usage_all_attempts": r.get("usage_all_attempts", r["usage"])}
         for r in superseded], default=str))


def load_superseded(run_dir: Path) -> list[dict]:
    path = run_dir / "superseded.json"
    return json.loads(path.read_text()) if path.is_file() else []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--judge-id", default="J5", help="which judge's verdicts to merge for rubric items")
    args = parser.parse_args()
    print(f"graded -> {grade_dir(args.run_dir, args.judge_id)}")


if __name__ == "__main__":
    main()
