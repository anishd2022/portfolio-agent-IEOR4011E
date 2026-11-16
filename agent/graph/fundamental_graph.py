from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from agent.contract import Request
from agent.graph.studio import studio_as_of, studio_output
from agent.fundamental.handle import handle
from ask_fundamental import tickers_for


class FundamentalState(TypedDict, total=False):
    question: str
    tickers: list[str]
    as_of: str | None      # input: YYYY-MM-DD to replay a date; empty means today
    as_of_used: str        # output: the cut-off this run used
    text: str
    rows: list[dict]
    citations: list[dict]
    passages: list[dict]
    gaps: list[dict]


def run_fundamental(state: FundamentalState) -> dict:
    # Same inputs as ask_fundamental.py: tickers come from the question only, never
    # from the previous run. as_of is this run's input (empty: today); the output
    # clears it (agent/graph/studio.py).
    question = state["question"]
    tickers = list(tickers_for(question))
    as_of = studio_as_of(state)
    result = handle(Request(question, tuple(tickers), as_of))
    return {"tickers": tickers, **studio_output(result, as_of)}


fundamental_graph = StateGraph(FundamentalState)
fundamental_graph.add_node("fundamental", run_fundamental)
fundamental_graph.add_edge(START, "fundamental")
fundamental_graph.add_edge("fundamental", END)
fundamental_graph = fundamental_graph.compile()
