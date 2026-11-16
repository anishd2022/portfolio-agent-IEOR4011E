"""Ask one finance question and print each subagent the coordinator called.

Run from the repo root:

    python ask_financial_agent.py
    python ask_financial_agent.py "What was Coca-Cola's revenue last year?"

Type a question only. The coordinator decides which of Fundamental, Macro, and
Quant should run, rewrites the question for each, and this script prints each
agent's answer on its own. A blank line ends the session. Until then, a later
question can refer to an earlier one. Each answer still prints only the agents
that ran for that question. There is no combined answer until the validator exists.
"""

import sys

from agent.coordinator.route import Route, remember, route
from agent.coordinator.run import dispatch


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
    """Route one question, call the planned agents, and print each result.

    history is the earlier turns of this session. The printed results are only
    the agents that ran for this question.
    """
    routed = route(question, history=history, model=model)
    if routed.reply:
        print("\n" + routed.reply)
        return {
            "reply": routed.reply,
            "plan": (),
            "results": {},
            "history": remember(history, question, routed.reply, {}),
        }
    _print_plan(routed)
    results = dispatch(routed, handlers)
    for task in routed.plan:
        _print_result(task, results[task.agent])
    return {
        "reply": None,
        "plan": routed.plan,
        "results": results,
        "history": remember(history, question, None, results),
    }


def _print_plan(routed: Route) -> None:
    print("\nRouted:")
    for task in routed.plan:
        print(f"  {task.agent}: {task.question}")
        print(f"  tickers: {', '.join(task.tickers) or 'none'}")


def _print_result(task, result) -> None:
    print(f"\n[{task.agent}]")
    print(result.text)
    for row in result.rows:
        shown = {
            key: row[key]
            for key in ("ticker", "concept", "metric", "value", "display", "period_end")
            if key in row and row[key] not in (None, "")
        }
        if shown:
            print("  row:", shown)
    for citation in result.citations:
        print("  cite:", citation.id, citation.concept)
    for gap in result.gaps:
        print("  gap:", gap.kind, gap.name)


if __name__ == "__main__":
    main()
