"""What the single-agent Studio graphs (fundamental, quant, macro) share.

The cut-off date: a run uses the `as_of` typed into that run's input (YYYY-MM-DD), so an
evaluation question can be replayed on its own date, which matters most for Macro's
point-in-time vintages. With no `as_of`, the run uses today.

Studio keeps a thread's state between runs, so a date typed once would stick to every
later run. The node therefore clears `as_of` on the way out and reports the date it
actually used as `as_of_used`.

The output keeps the whole Result in the pipeline's shape (agent.graph.nodes.result_dict):
all citation fields, including Quant's window (form) and metric (concept).
"""

from __future__ import annotations

from datetime import date

from agent.contract import Result
from agent.graph.nodes import result_dict


def studio_as_of(state: dict) -> str:
    value = state.get("as_of")
    if value in (None, ""):
        return date.today().isoformat()
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError as error:
        raise ValueError(f"as_of must be a date like 2026-11-10, not {value!r}") from error


def studio_output(result: Result, as_of_used: str) -> dict:
    return {**result_dict(result), "as_of": None, "as_of_used": as_of_used}
