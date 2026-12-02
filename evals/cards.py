"""Render evals/experiments.yaml as experiment cards. Reads saved files only; no API calls.

    python -m evals.cards        -> evals/results/experiment_cards.md

A card shows whether its source report exists yet. Its `actual` and `interpretation` are written by a person from
that report; this script never summarises results on its own.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FIELDS = [("question", "Research question"), ("hypothesis", "Hypothesis"), ("method", "Methodology"),
          ("expected", "Expected result"), ("metrics", "Metrics"), ("actual", "Actual result"),
          ("interpretation", "Interpretation"), ("limitations", "Limitations"), ("next_step", "Recommended next step")]


def render() -> Path:
    data = yaml.safe_load((ROOT / "evals" / "experiments.yaml").read_text())
    md = ["# Experiment cards", ""]
    for e in data["experiments"]:
        source = ROOT / e["source"]
        md += [f"## {e['id']}. {e['title']}", "",
               f"Source report: `{e['source']}` ({'available' if source.is_file() else 'not generated yet'})", ""]
        md += [f"- **{label}:** {e.get(key, 'pending')}" for key, label in FIELDS]
        md.append("")
    out = ROOT / "evals" / "results" / "experiment_cards.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(md))
    return out


if __name__ == "__main__":
    print(f"cards -> {render()}")
