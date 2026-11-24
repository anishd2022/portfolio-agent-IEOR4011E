"""Ask one finance question through the same pipeline as LangGraph.

Run from the repo root:

    python ask_financial_agent.py
    python ask_financial_agent.py "What was Coca-Cola's revenue last year?"

Type a question only. The coordinator routes it, the planned agents run, and the
validator checks their results. A check another round could fix goes back to the
coordinator. When the checks pass, the compiler writes the one answer this script
prints. A blank line ends the session. Until then a later question can refer to an
earlier one.
"""

import sys

from agent.graph.coordinator import coordinate
from agent.graph.graph import build_graph


def main(model=None, handlers=None):
    if len(sys.argv) > 1:
        ask(" ".join(sys.argv[1:]), model=model, handlers=handlers)
        return
    history = []
    while True:
        question = input("\nQuestion (blank to quit): ").strip()
        if not question:
            break
        history = ask(question, model=model, handlers=handlers, history=history)["history"]


def ask(question: str, *, model=None, handlers=None, history=()) -> dict:
    """Run one question through the pipeline graph and print the answer.

    history is the earlier turns of this session. model and handlers are for tests,
    so a scripted coordinator and fake agents can run without calling OpenAI.
    """
    graph = build_graph(
        coordinate=(lambda state: coordinate(state, model=model)) if model is not None else None,
        handlers=handlers,
    )
    state = graph.invoke({
        "question": question,
        "revisions": 0,
        "history": list(history or ()),
    })
    _print_state(state)
    return state


def _print_state(state: dict) -> None:
    if state.get("reply") and not state.get("answer"):
        print("\n" + state["reply"])
        return
    plan = state.get("plan") or []
    report = state.get("validation") or {}
    rounds = report.get("rounds") or []
    if plan:
        label = "Last plan:" if len(rounds) > 1 else "Routed:"
        print(f"\n{label}")
        for task in plan:
            tickers = ", ".join(task.get("tickers") or []) or "none"
            print(f"  {task['agent']}: {task['question']}")
            print(f"  tickers: {tickers}")
    sent = [item for rnd in rounds for item in (rnd.get("feedback") or [])]
    if sent:
        print("\nSent back:")
        for item in sent:
            print(f"  {item}")
    print("\n" + (state.get("answer") or "(no answer)"))
    results = state.get("results") or {}
    names = ", ".join(results) or "none"
    print(f"\nAgents called: {names} | rounds: {len(rounds)} | verdict: {report.get('verdict', '-')}")
    for check in report.get("checks") or []:
        if check.get("status") != "pass":
            print(f"  {check['agent']}.{check['check']}: {check['status']} {check['detail']}")


if __name__ == "__main__":
    main()
