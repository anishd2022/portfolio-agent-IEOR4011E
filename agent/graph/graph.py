"""Wire the pipeline: coordinator -> subagents (in parallel) -> validator -> answer.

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

from agent.graph import coordinator as coordinator_module
from agent.graph import validator as validator_module
from agent.graph.nodes import Handler, default_handlers, make_agent_node
from agent.graph.state import AGENTS, MAX_REVISIONS, PipelineState


def build_graph(
    coordinate: Callable[[PipelineState], dict] | None = None,
    validate: Callable[[PipelineState], dict] | None = None,
    handlers: dict[str, Handler] | None = None,
):
    """Build and compile the pipeline.

    Tests pass fake coordinate/validate/handlers so nothing calls OpenAI.
    Leave them as None to use the files in this package and the real subagents.
    """
    coordinate = coordinate or coordinator_module.coordinate
    validate = validate or validator_module.validate
    handlers = handlers or default_handlers()

    graph = StateGraph(PipelineState)
    graph.add_node("coordinator", coordinate)
    for name in AGENTS:
        graph.add_node(name, make_agent_node(name, handlers[name]))
        graph.add_edge(name, "validator")
    graph.add_node("validator", validate)

    graph.add_edge(START, "coordinator")
    graph.add_conditional_edges("coordinator", _after_coordinator, [*AGENTS, "validator", END])
    graph.add_conditional_edges("validator", _after_validator, ["coordinator", END])
    return graph.compile()


def _after_coordinator(state: PipelineState):
    """A reply (refusal or question for the user) ends the run. Otherwise run only the planned agents, in parallel."""
    if state.get("reply"):
        return END
    plan = state.get("plan") or []
    if not plan:
        return "validator"
    as_of = state.get("as_of")
    return [Send(task["agent"], {"task": task, "as_of": as_of}) for task in plan]


def _after_validator(state: PipelineState):
    """Finish when the validator wrote an answer. Loop back only for a revision within the cap."""
    if state.get("answer") is not None:
        return END
    if state.get("feedback") and state.get("revisions", 0) <= MAX_REVISIONS:
        return "coordinator"
    return END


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
    print(state.get("answer") or "(no answer)")
    print(f"\nAgents called: {', '.join(state.get('results', {})) or 'none'}")
    print(f"Revisions: {state.get('revisions', 0)}  Citations: {len(state.get('citations', []))}")


if __name__ == "__main__":
    main()
