"""LangGraph wrapper around agent.coordinator.route.

The routing rules live in that package. This function only maps pipeline state
onto route(), and clears the previous question's results when the run is new.
"""

from __future__ import annotations

from agent.coordinator.flow import fill_step, split_flow
from agent.coordinator.route import route
from agent.graph.state import PipelineState


def coordinate(state: PipelineState, model=None) -> dict:
    question = (state.get("question") or "").strip()
    # revisions == 0 is a new question, including a second question on the same Studio
    # thread. A revision round has already incremented the counter, so it keeps results.
    fresh = state.get("revisions", 0) == 0
    # The agents come back here when a later step is still waiting. That call does
    # not route again: a new route would treat this as a new question and drop the
    # figure the first agent just returned.
    if state.get("returning"):
        return _next_step(state)

    if not question:
        return {
            "reply": "Ask a finance question.",
            "plan": [],
            "flow": [],
            "returning": False,
            "feedback": [],
            **_drop_previous(fresh),
        }

    routed = route(
        question,
        as_of=state.get("as_of"),
        feedback=() if fresh else (state.get("feedback") or ()),
        results={} if fresh else (state.get("results") or {}),
        history=state.get("history") or (),
        model=model,
    )
    plan = [task.as_dict() for task in routed.plan]
    # A new question can carry a later Quant step. A revision is the validator's
    # loop, and that loop plans for itself, so it does not keep the earlier flow.
    flow: list[dict] = []
    if fresh and not routed.reply:
        plan, flow = split_flow(question, plan)
    return {
        "reply": routed.reply,
        "plan": plan,
        "flow": flow,
        "returning": bool(plan) and not routed.reply,
        "as_of": routed.as_of,
        "feedback": [],
        **_drop_previous(fresh),
    }


def _next_step(state: PipelineState) -> dict:
    """Paste the filing figure into the next planned step. No model call."""
    flow = [step for step in (state.get("flow") or []) if isinstance(step, dict)]
    task = fill_step(flow[0], state.get("results") or {}) if flow else None
    if task is None:
        return {"plan": [], "flow": [], "returning": False, "reply": None, "feedback": []}
    return {
        "plan": [task],
        "flow": flow[1:],
        "returning": True,
        "reply": None,
        "feedback": [],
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
