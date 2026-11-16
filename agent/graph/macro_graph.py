"""Macro-only LangGraph for Studio and local tuning.

This follows the Fundamental- and Quant-only Studio graph pattern: one question
in, call macro.handle(), and expose the agent's text, rows, citations, and gaps.
The central pipeline continues to use PipelineState and make_agent_node("macro", ...)
from agent.graph.state and agent.graph.nodes; this file does not duplicate them.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from agent.contract import Request
from agent.graph.studio import studio_as_of, studio_output
from agent.macro.handle import handle


class MacroState(TypedDict, total=False):
    question: str
    as_of: str | None      # input: YYYY-MM-DD to replay a date; empty means today
    as_of_used: str        # output: the cut-off this run used
    text: str
    rows: list[dict]
    citations: list[dict]
    passages: list[dict]
    gaps: list[dict]


def run_macro(state: MacroState) -> dict:
    # as_of is this run's input (empty: today), so an evaluation date can be replayed
    # against the point-in-time vintages. The output clears it so it does not leak
    # into the next Studio turn (agent/graph/studio.py).
    question = state["question"]
    as_of = studio_as_of(state)
    result = handle(Request(question, (), as_of))
    return studio_output(result, as_of)


macro_graph = StateGraph(MacroState)
macro_graph.add_node("macro", run_macro)
macro_graph.add_edge(START, "macro")
macro_graph.add_edge("macro", END)
macro_graph = macro_graph.compile()
