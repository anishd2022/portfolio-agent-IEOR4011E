from datetime import date

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from agent.contract import Request
from agent.fundamental.handle import handle
from ask_fundamental import tickers_for


class FundamentalState(TypedDict, total=False):
    question: str
    tickers: list[str]
    as_of: str | None
    text: str
    rows: list[dict]
    gaps: list[dict]


def run_fundamental(state: FundamentalState) -> dict:
    # Same inputs as ask_fundamental.py: read the question only. Tickers and the
    # cut-off already in state are from the previous run, so a new question must
    # not keep them.
    question = state["question"]
    tickers = list(tickers_for(question))
    as_of = date.today().isoformat()
    result = handle(Request(question, tuple(tickers), as_of))
    return {
        "tickers": tickers,
        "as_of": as_of,
        "text": result.text,
        "rows": [dict(row) for row in result.rows],
        "gaps": [{"kind": gap.kind, "name": gap.name} for gap in result.gaps],
    }


fundamental_graph = StateGraph(FundamentalState)
fundamental_graph.add_node("fundamental", run_fundamental)
fundamental_graph.add_edge(START, "fundamental")
fundamental_graph.add_edge("fundamental", END)
fundamental_graph = fundamental_graph.compile()
