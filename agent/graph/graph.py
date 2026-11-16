"""Wire the pipeline: coordinator -> the subagents that were planned, in parallel.

The validator is not on this graph. `agent/graph/validator.py` stays for the teammate
who owns that piece. This graph stops after the planned agents so each one's result
is visible on its own.

Run a question end to end (needs OPENAI_API_KEY in .env, because the real subagents call the model):

    python -m agent.graph.graph "What was Coca-Cola's revenue last year?" --tickers KO

Print the pipeline diagram as Mermaid text (GitHub renders it inside a ```mermaid block):

    python -m agent.graph.graph --draw
"""

from __future__ import annotations

import argparse
from typing import Callable

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agent.coordinator.route import remember
from agent.graph import coordinator as coordinator_module
from agent.graph.nodes import Handler, default_handlers, make_agent_node
from agent.graph.state import AGENTS, PipelineState


def build_graph(
    coordinate: Callable[[PipelineState], dict] | None = None,
    handlers: dict[str, Handler] | None = None,
):
    """Build and compile the pipeline.

    Tests pass a fake coordinate and fake handlers so nothing calls OpenAI.
    Leave them as None to use the coordinator in this package and the real subagents.
    """
    coordinate = coordinate or coordinator_module.coordinate
    handlers = handlers or default_handlers()

    graph = StateGraph(PipelineState)
    graph.add_node("coordinator", coordinate)
    graph.add_node("record", record_turn)
    for name in AGENTS:
        graph.add_node(name, make_agent_node(name, handlers[name]))
        graph.add_edge(name, "record")
    graph.add_edge("record", END)

    graph.add_edge(START, "coordinator")
    graph.add_conditional_edges("coordinator", _after_coordinator, [*AGENTS, "record"])
    return graph.compile()


def record_turn(state: PipelineState) -> dict:
    """Save this turn for the rest of the thread. The saved text is not the next answer."""
    agents = {} if state.get("reply") else (state.get("results") or {})
    return {
        "history": remember(
            state.get("history"),
            state.get("question") or "",
            state.get("reply"),
            agents,
        )
    }


def _after_coordinator(state: PipelineState):
    """A reply, or an empty plan, ends the run. Otherwise run only the planned agents, in parallel."""
    if state.get("reply"):
        return "record"
    plan = state.get("plan") or []
    if not plan:
        return "record"
    as_of = state.get("as_of")
    return [Send(task["agent"], {"task": task, "as_of": as_of}) for task in plan]


def ask(question: str, tickers: tuple[str, ...] = (), as_of: str | None = None, graph=None) -> PipelineState:
    """Run one question through the pipeline and return the final state."""
    graph = graph or build_graph()
    return graph.invoke({"question": question, "tickers": list(tickers), "as_of": as_of, "revisions": 0})


def mermaid(graph=None) -> str:
    """The pipeline as Mermaid text, for plans/graph.md and the slides."""
    graph = graph or build_graph(handlers={name: _unused for name in AGENTS})
    return graph.get_graph().draw_mermaid()


def _unused(request):  # placeholder handler for drawing only
    raise RuntimeError("drawing only")


# The compiled pipeline. `langgraph dev` loads this name from langgraph.json.
graph = build_graph()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a question through the LangGraph pipeline.")
    parser.add_argument("question", nargs="?", help="the finance question")
    parser.add_argument("--tickers", nargs="*", default=[], help="optional tickers, e.g. KO PEP")
    parser.add_argument("--as-of", default=None, help="data cut-off date, YYYY-MM-DD")
    parser.add_argument("--draw", action="store_true", help="print the pipeline as Mermaid text and exit")
    args = parser.parse_args()

    if args.draw:
        print(mermaid())
        return
    if not args.question:
        parser.error("give a question, or --draw")

    state = ask(args.question, tuple(args.tickers), args.as_of)
    if state.get("reply"):
        print(state["reply"])
        return
    results = state.get("results") or {}
    if not results:
        print("(no agent ran)")
    for name, result in results.items():
        print(f"[{name}]\n{result.get('text', '')}\n")
    print(f"Agents called: {', '.join(results) or 'none'}")


if __name__ == "__main__":
    main()
