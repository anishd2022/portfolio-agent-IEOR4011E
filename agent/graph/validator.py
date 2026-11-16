"""PLACEHOLDER validator. Sanskriti replaces this file on the `validator` branch.

The real validator keeps the same signature and return shape:

    validate(state) -> {"answer": str, "answer_rows": [...], "citations": [...]}   finish
    validate(state) -> {"feedback": [...], "revisions": n + 1}                      one more round

Planned checks (see plans/graph.md): collect every result; send fillable gaps back while
revisions < MAX_REVISIONS; write the answer only from the results; flag any number no
subagent returned.

This placeholder makes no model call and never asks for a revision: it joins each
subagent's text, collects their rows and citations, and lists the gaps.
"""

from __future__ import annotations

from agent.contract import Result
from agent.graph.nodes import result_dict
from agent.graph.state import PipelineState


def _as_dict(result: Result | dict) -> dict:
    return result_dict(result) if isinstance(result, Result) else result


def validate(state: PipelineState) -> dict:
    results = state.get("results") or {}
    parts, rows, citations, gaps = [], [], [], []
    for name, result in results.items():
        view = _as_dict(result)
        parts.append(f"[{name}] {view['text']}".strip())
        rows.extend(dict(row, agent=name) for row in view["rows"])
        citations.extend(view["citations"])
        gaps.extend(f"{name}: {gap['kind']} ({gap['name']})" for gap in view["gaps"])
    if gaps:
        parts.append("Still missing: " + "; ".join(gaps))
    answer = "\n\n".join(parts) if parts else "No subagent returned a result."
    return {"answer": answer, "answer_rows": rows, "citations": citations}
