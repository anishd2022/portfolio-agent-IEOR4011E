"""Score 2 (quality judge) on ONE saved answer, e.g. the Apple answer from the demo video.

    python -m evals.score_one answer.txt
    python -m evals.score_one answer.txt --question "..." --as-of 2026-11-17

Paste the agent's full answer into answer.txt first. Uses the same judge prompt, rubric and model as the
final run (evals/quality_judge.py). One judge call, well under one cent. Scores are provisional, like the run's.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from evals import quality_judge

DEFAULT_QUESTION = ("What are Apple's current P/E and market cap, and what were its total return, volatility, and Sharpe "
                    "ratio over the last year?")

# Answer key for AAPL as of 2026-11-17 (the date the demo question is presented as asked).
DEFAULT_EXPECTED = [
    {"name": "AAPL P/E ratio", "value": 39.29, "unit": "ratio"},
    {"name": "AAPL share price", "value": 352.78, "unit": "usd_per_share"},
    {"name": "AAPL one-year return", "value": 0.3236, "unit": "fraction"},
    {"name": "AAPL annualised volatility (1 year)", "value": 0.2493, "unit": "fraction"},
    {"name": "AAPL Sharpe ratio (1 year)", "value": 1.26, "unit": "ratio"},
]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("answer_file", type=Path)
    p.add_argument("--question", default=DEFAULT_QUESTION)
    p.add_argument("--as-of", default="2026-11-17")
    args = p.parse_args()

    item = SimpleNamespace(spec={}, expected=DEFAULT_EXPECTED, as_of=args.as_of, question=args.question,
                           disposition="answer")
    out = quality_judge.score_answer(item, args.answer_file.read_text())
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
