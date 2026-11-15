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

from agent.graph.state import PipelineState


def validate(state: PipelineState) -> dict:
    results = state.get("results") or {}
    parts, rows, citations, gaps = [], [], [], []
    for name, result in results.items():
        parts.append(f"[{name}] {result.text}".strip())
        rows.extend(dict(row, agent=name) for row in result.rows)
        citations.extend(result.citations)
        gaps.extend(f"{name}: {gap.kind} ({gap.name})" for gap in result.gaps)
    if gaps:
        parts.append("Still missing: " + "; ".join(gaps))
    answer = "\n\n".join(parts) if parts else "No subagent returned a result."
    return {"answer": answer, "answer_rows": rows, "citations": citations}
