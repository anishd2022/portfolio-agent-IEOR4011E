"""LangGraph wrapper around agent.coordinator.route.

The routing rules live in that package. This function only maps pipeline state
onto route(), and clears the previous question's results when the run is new.
"""

from __future__ import annotations

from agent.coordinator.route import route
from agent.graph.state import PipelineState


def coordinate(state: PipelineState, model=None) -> dict:
    question = (state.get("question") or "").strip()
    # revisions == 0 is a new question, including a second question on the same Studio
    # thread. A revision round has already incremented the counter, so it keeps results.
    fresh = state.get("revisions", 0) == 0
    if not question:
        return {"reply": "Ask a finance question.", "plan": [], "feedback": [], **_drop_previous(fresh)}

    routed = route(
        question,
        as_of=state.get("as_of"),
        feedback=() if fresh else (state.get("feedback") or ()),
        results={} if fresh else (state.get("results") or {}),
        history=state.get("history") or (),
        model=model,
    )
    return {
        "reply": routed.reply,
        "plan": [task.as_dict() for task in routed.plan],
        "as_of": routed.as_of,
        "feedback": [],
        **_drop_previous(fresh),
    }


def _drop_previous(fresh: bool) -> dict:
    """Forget the last question's answer. A revision round still needs those results."""
    if not fresh:
        return {}
    return {
        "results": {"__reset__": True},
        "answer": None,
        "answer_rows": [],
        "citations": [],
    }
