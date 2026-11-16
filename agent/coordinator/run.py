"""Call the subagents named in a route. Each handle() stays as it is."""

from __future__ import annotations

from agent.contract import Gap, Request, Result
from agent.coordinator.route import Route


def dispatch(routed: Route, handlers=None) -> dict[str, Result]:
    """Run the planned agents and return each Result under that agent's name.

    An empty plan runs nothing. One agent failing does not stop the others.
    """
    if routed.reply or not routed.plan:
        return {}
    handlers = handlers or _handlers()
    results = {}
    for task in routed.plan:
        request = Request(task.question, task.tickers, routed.as_of)
        try:
            results[task.agent] = handlers[task.agent](request)
        except Exception as error:
            results[task.agent] = Result(
                text=f"The {task.agent} agent could not answer: {type(error).__name__}: {error}",
                rows=(),
                passages=(),
                citations=(),
                gaps=(Gap("agent_error", task.agent),),
            )
    return results


def _handlers() -> dict:
    from agent.fundamental.handle import handle as fundamental
    from agent.macro.handle import handle as macro
    from agent.quant.handle import handle as quant

    return {"fundamental": fundamental, "macro": macro, "quant": quant}
