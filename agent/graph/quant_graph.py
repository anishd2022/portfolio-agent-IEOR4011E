"""Quant-only LangGraph for Studio and local tuning.

Same shape as the Fundamental-only graph: one question in, resolve tickers, call
quant.handle(), return the agent's own text/rows/citations/gaps. Use this graph
to optimize the Quant prompt and tools without the coordinator or the other agents.
"""

from __future__ import annotations

from datetime import date

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from agent.contract import Request
from agent.quant.handle import handle
from ask_quant import tickers_for


class QuantState(TypedDict, total=False):
    question: str
    tickers: list[str]
    as_of: str | None
    text: str
    rows: list[dict]
    citations: list[dict]
    gaps: list[dict]


def run_quant(state: QuantState) -> dict:
    # Read the question only. Tickers and as_of already in state are from the
    # previous Studio turn, so a new question must not keep them.
    question = state["question"]
    tickers = list(tickers_for(question))
    as_of = state.get("as_of") or date.today().isoformat()
    result = handle(Request(question, tuple(tickers), as_of))
    return {
        "tickers": tickers,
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


quant_graph = StateGraph(QuantState)
quant_graph.add_node("quant", run_quant)
quant_graph.add_edge(START, "quant")
quant_graph.add_edge("quant", END)
quant_graph = quant_graph.compile()
