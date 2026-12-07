"""Wire the pipeline: coordinator -> planned subagents in parallel -> validator -> compiler -> answer.

A price multiple is planned as two steps before anyone runs. The first step's agents
come back to the coordinator, which gives Quant the filing figure. The validator sees
the finished steps once. It does not sit between them.

The validator checks every result (agent/graph/validator.py). When a check fails that
another round could fix, it sends feedback back to the coordinator, which re-plans and
may call several agents. When feedback is empty, the compiler (agent/graph/compiler.py)
writes the answer. After MAX_REVISIONS rounds the compiler still writes from what is
there; what is still missing goes in validation["notes"].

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

from agent import telemetry
from agent.coordinator.route import collapse_plan, remember
from agent.graph import coordinator as coordinator_module
from agent.graph.compiler import make_compiler
from agent.graph.validator import make_validator
from agent.graph.nodes import Handler, default_handlers, make_agent_node
from agent.graph.state import AGENTS, PipelineState


def build_graph(
    coordinate: Callable[[PipelineState], dict] | None = None,
    handlers: dict[str, Handler] | None = None,
    validate: Callable[[PipelineState], dict] | None = None,
    compiler: Callable[[PipelineState], dict] | None = None,
):
    """Build and compile the pipeline.

    Tests pass a fake coordinate and fake handlers so nothing calls OpenAI.
    Leave them as None to use the coordinator in this package and the real subagents.
    The validator calls the content judge unless VALIDATOR_JUDGE=off. The compiler calls
    the chat model unless VALIDATOR_COMPOSE=stitch.
    """
    coordinate = coordinate or coordinator_module.coordinate
    handlers = handlers or default_handlers()
    validate = validate or make_validator()
    compiler = compiler or make_compiler()

    graph = StateGraph(PipelineState)
    graph.add_node("coordinator", telemetry.tagged("coordinator", coordinate))
    graph.add_node("validator", telemetry.tagged("validator", validate))
    graph.add_node("compiler", telemetry.tagged("compiler", compiler))
    graph.add_node("record", record_turn)
    for name in AGENTS:
        graph.add_node(name, make_agent_node(name, handlers[name]))
        graph.add_conditional_edges(name, _after_agent, ["coordinator", "validator"])
    graph.add_edge("compiler", "record")
    graph.add_edge("record", END)

    graph.add_edge(START, "coordinator")
    graph.add_conditional_edges("coordinator", _after_coordinator, [*AGENTS, "validator", "record"])
    graph.add_conditional_edges("validator", _after_validator, ["coordinator", "compiler"])
    return graph.compile()


def record_turn(state: PipelineState) -> dict:
    """Save this turn for the rest of the thread, and reset the round counter for the next question.

    The saved text is not the next answer. revisions goes back to 0 so the coordinator
    treats the next message on this thread as a new question, not as a revision round.
    """
    answered = bool(state.get("answer"))
    agents = (state.get("results") or {}) if answered or not state.get("reply") else {}
    return {
        "history": remember(
            state.get("history"),
            state.get("question") or "",
            None if answered else state.get("reply"),
            agents,
        ),
        "revisions": 0,
        "feedback": [],
        "flow": [],
        "returning": False,
    }


def _after_coordinator(state: PipelineState):
    """Run only the planned agents, in parallel.

    On the first round a reply, or an empty plan, ends the run. On a revision round the
    validator still writes the answer from the results it already has.
    """
    revising = (state.get("revisions") or 0) > 0
    if state.get("reply"):
        return "validator" if revising else "record"
    plan = collapse_plan(state.get("plan") or [])
    if not plan:
        if revising or _has_results(state):
            return "validator"
        return "record"
    as_of = state.get("as_of")
    results = state.get("results") or {}
    sends = []
    for task in plan:
        payload = {"task": task, "as_of": as_of}
        prior = results.get(task["agent"])
        if isinstance(prior, dict):
            payload["prior"] = prior
        sends.append(Send(task["agent"], payload))
    return sends


def _after_agent(state: PipelineState):
    """Come back to the coordinator only when it already planned a later step."""
    if state.get("returning") and state.get("flow"):
        return "coordinator"
    return "validator"


def _has_results(state: PipelineState) -> bool:
    return any(name != "__reset__" for name in (state.get("results") or {}))


def _after_validator(state: PipelineState):
    """Feedback means one more round through the coordinator. Otherwise the compiler writes the answer."""
    return "coordinator" if state.get("feedback") else "compiler"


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
    print(state.get("answer") or "(no answer)")
    report = state.get("validation") or {}
    rounds = report.get("rounds") or []
    print(f"\nAgents called: {', '.join(results) or 'none'} | rounds: {len(rounds)} | verdict: {report.get('verdict', '-')}")
    for check in report.get("checks") or []:
        if check["status"] != "pass":
            print(f"  {check['agent']}.{check['check']}: {check['status']} {check['detail']}")


if __name__ == "__main__":
    main()
