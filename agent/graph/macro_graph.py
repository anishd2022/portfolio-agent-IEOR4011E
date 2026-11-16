"""Macro-only LangGraph for Studio and local tuning.

This follows the Fundamental- and Quant-only Studio graph pattern: one question
in, call macro.handle(), and expose the agent's text, rows, citations, and gaps.
The central pipeline continues to use PipelineState and make_agent_node("macro", ...)
from agent.graph.state and agent.graph.nodes; this file does not duplicate them.
"""

from __future__ import annotations

from datetime import date

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from agent.contract import Request
from agent.macro.handle import handle


class MacroState(TypedDict, total=False):
    question: str
    as_of: str | None
    text: str
    rows: list[dict]
    citations: list[dict]
    gaps: list[dict]


def run_macro(state: MacroState) -> dict:
    # Read only the new question. A prior Studio turn's as_of must not leak into
    # this run; the point-in-time cut is fixed when the node starts.
    question = state["question"]
    as_of = date.today().isoformat()
    result = handle(Request(question, (), as_of))
    return {
        "as_of": as_of,
        "text": result.text,
        "rows": [dict(row) for row in result.rows],
        "citations": [
            {
                "source": citation.source,
                "ticker": citation.ticker,
                "date": citation.date,
                "id": citation.id,
            }
            for citation in result.citations
        ],
        "gaps": [{"kind": gap.kind, "name": gap.name} for gap in result.gaps],
    }


macro_graph = StateGraph(MacroState)
macro_graph.add_node("macro", run_macro)
macro_graph.add_edge(START, "macro")
macro_graph.add_edge("macro", END)
macro_graph = macro_graph.compile()
