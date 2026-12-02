"""One graph node per subagent. Each node only calls that agent's existing handle().

A node receives one Task from the coordinator (through LangGraph's Send) and returns
{"results": {agent_name: dict}}. If an agent fails, the node returns a dict that
says so, with an "agent_error" gap, so one failed agent does not stop the others.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Callable

from agent import telemetry
from agent.contract import Gap, Request, Result

Handler = Callable[[Request], Result]


def result_dict(result: Result) -> dict:
    """Plain data the local server can save. handle() still returns a Result."""
    return {
        "text": result.text,
        "rows": [dict(row) for row in result.rows],
        "passages": [dict(row) for row in result.passages],
        "citations": [asdict(citation) for citation in result.citations],
        "gaps": [{"kind": gap.kind, "name": gap.name} for gap in result.gaps],
    }


def default_handlers() -> dict[str, Handler]:
    """The real subagents. Imported here so tests can run with fake handlers instead."""
    from agent.fundamental.handle import handle as fundamental
    from agent.macro.handle import handle as macro
    from agent.quant.handle import handle as quant

    return {"fundamental": fundamental, "macro": macro, "quant": quant}


def make_agent_node(name: str, handler: Handler):
    """Wrap one subagent's handle() as a LangGraph node."""

    def node(payload: dict) -> dict:
        task = payload["task"]
        request = Request(task["question"], tuple(task.get("tickers", ())), payload.get("as_of"))
        try:
            result = handler(request)
        except Exception as error:  # keep the pipeline going and report the failure as a gap
            result = Result(
                text=f"The {name} agent could not answer: {type(error).__name__}: {error}",
                rows=(),
                passages=(),
                citations=(),
                gaps=(Gap("agent_error", name),),
            )
        return {"results": {name: result_dict(result)}}

    node.__name__ = f"run_{name}"
    return telemetry.tagged(name, node)
