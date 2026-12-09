"""One model and reasoning setting for every system in an evaluation run.

Since PR #29 (`e7be465`), live_model() defaults to reasoning effort "medium" for every component except the
compiler ("low"). An evaluation must not mix efforts across systems or components, so the runner and the judge
call apply() once: it sets OPENAI_REASONING_EFFORT for the whole process and refuses a run where a
<COMPONENT>_REASONING_EFFORT variable would give one component a different effort.

Default "none" reproduces the setting of every result so far (Round 1, A2 and Round 2 all ran with
reasoning_effort=none). Pass --reasoning-effort medium to evaluate the setting the demo now uses.

Model: every component uses loop.OPENAI_MODEL unless a config deliberately overrides one component through
<COMPONENT>_MODEL (C3's validator, judge J1). describe() records what each component actually used.
"""

from __future__ import annotations

import os

from agent import loop

DEFAULT_EFFORT = "none"
# Components that make model calls in an evaluated system or in grading.
COMPONENTS = ("standalone", "single_agent", "coordinator", "fundamental", "macro", "quant", "validator",
              "compiler", "judge", "judge_alt")


def add_argument(parser) -> None:
    parser.add_argument("--reasoning-effort", default=DEFAULT_EFFORT, choices=loop.REASONING_EFFORTS,
                        help=f"one reasoning effort for every system and component (default {DEFAULT_EFFORT}, the "
                             "setting of all earlier results)")


def apply(effort: str) -> None:
    """Set one effort process-wide. Refuses per-component effort overrides that would differ."""
    if effort not in loop.REASONING_EFFORTS:
        raise SystemExit(f"--reasoning-effort must be one of {', '.join(loop.REASONING_EFFORTS)}")
    loop._load_env()  # .env could hold a component override; read it before checking
    clashes = {k: v for k, v in os.environ.items()
               if k.endswith("_REASONING_EFFORT") and k != "OPENAI_REASONING_EFFORT" and v.strip().lower() != effort}
    if clashes:
        raise SystemExit("Per-component reasoning efforts would make systems differ: "
                         + ", ".join(f"{k}={v}" for k, v in sorted(clashes.items()))
                         + f". Remove them or run with --reasoning-effort matching them.")
    os.environ["OPENAI_REASONING_EFFORT"] = effort


def describe() -> dict:
    """The model and effort each component would use now (recorded in meta.json)."""
    out = {}
    for component in COMPONENTS:
        name = component.upper()
        out[component] = {
            "model": loop._setting(name, "MODEL") or loop.OPENAI_MODEL,
            "base_url": loop._setting(name, "BASE_URL") or loop.OPENAI_BASE_URL,
            "reasoning_effort": loop.effective_reasoning_effort(name),
        }
    return out
