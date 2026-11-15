from langgraph.graph import END, START, StateGraph
from typing import TypedDict

from agent.fundamental.handle import handle
from agent.contract import Request


class FundamentalState(TypedDict, total=False):
    question: str
    tickers: list[str]
    as_of: str | None
    text: str
    rows: list[dict]
    gaps: list[dict]


def run_fundamental(state: FundamentalState) -> dict:
    result = handle(Request(state["question"], tuple(state.get("tickers") or ()), state.get("as_of")))
    return {
        "text": result.text,
        "rows": [dict(row) for row in result.rows],
        "gaps": [{"kind": gap.kind, "name": gap.name} for gap in result.gaps],
    }


fundamental_graph = StateGraph(FundamentalState)
fundamental_graph.add_node("fundamental", run_fundamental)
fundamental_graph.add_edge(START, "fundamental")
fundamental_graph.add_edge("fundamental", END)
fundamental_graph = fundamental_graph.compile()
