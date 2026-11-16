"""Quant-only LangGraph for Studio and local tuning.

Same shape as the Fundamental-only graph: one question in, resolve tickers, call
quant.handle(), return the agent's own text/rows/citations/gaps. Use this graph
to optimize the Quant prompt and tools without the coordinator or the other agents.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from agent.contract import Request
from agent.graph.studio import studio_as_of, studio_output
from agent.quant.handle import handle
from ask_quant import tickers_for


class QuantState(TypedDict, total=False):
    question: str
    tickers: list[str]
    as_of: str | None      # input: YYYY-MM-DD to replay a date; empty means today
    as_of_used: str        # output: the cut-off this run used
    text: str
    rows: list[dict]
    citations: list[dict]
    passages: list[dict]
    gaps: list[dict]


def run_quant(state: QuantState) -> dict:
    # Tickers come from the question only, never from the previous Studio turn.
    # as_of is this run's input (empty: today); the output clears it (agent/graph/studio.py).
    question = state["question"]
    tickers = list(tickers_for(question))
    as_of = studio_as_of(state)
    result = handle(Request(question, tuple(tickers), as_of))
    return {"tickers": tickers, **studio_output(result, as_of)}


quant_graph = StateGraph(QuantState)
quant_graph.add_node("quant", run_quant)
quant_graph.add_edge(START, "quant")
quant_graph.add_edge("quant", END)
quant_graph = quant_graph.compile()
