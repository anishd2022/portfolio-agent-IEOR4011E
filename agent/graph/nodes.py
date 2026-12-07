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
        fresh = result_dict(result)
        prior = payload.get("prior")
        if isinstance(prior, dict):
            fresh = _keep_prior(prior, fresh)
        return {"results": {name: fresh}}

    node.__name__ = f"run_{name}"
    return telemetry.tagged(name, node)


def _keep_prior(prior: dict, fresh: dict) -> dict:
    """Keep an earlier result for this agent when a later call answers a different part.

    A P/E and a yield sensitivity are both Quant. The second call used to replace the
    first, so the multiple disappeared once the missing piece came back. Rows for a
    metric the new call recomputes are dropped. The rest stays, and so does its text.
    """
    fresh_rows = [row for row in fresh.get("rows") or [] if isinstance(row, dict)]
    covered = set()
    for row in fresh_rows:
        metric = str(row.get("metric") or row.get("concept") or "")
        if metric:
            covered.add((str(row.get("ticker") or ""), metric))
    kept_rows = []
    for row in prior.get("rows") or []:
        if not isinstance(row, dict):
            continue
        metric = str(row.get("metric") or row.get("concept") or "")
        if metric and (str(row.get("ticker") or ""), metric) in covered:
            continue
        kept_rows.append(row)
    prior_text = str(prior.get("text") or "").strip()
    fresh_text = str(fresh.get("text") or "").strip()
    # A redo of the same work replaces the text. A later call that leaves some
    # earlier rows untouched is answering a different part, so both texts stay.
    if kept_rows and prior_text and fresh_text and prior_text not in fresh_text:
        text = f"{prior_text}\n\n{fresh_text}"
    else:
        text = fresh_text or prior_text
    return {
        "text": text,
        "rows": [*kept_rows, *fresh_rows],
        "passages": [*_dicts(prior.get("passages")), *_dicts(fresh.get("passages"))],
        "citations": _unique([*_dicts(prior.get("citations")), *_dicts(fresh.get("citations"))]),
        "gaps": _unique([*_dicts(prior.get("gaps")), *_dicts(fresh.get("gaps"))]),
    }


def _dicts(value) -> list[dict]:
    return [item for item in value or [] if isinstance(item, dict)]


def _unique(items: list[dict]) -> list[dict]:
    kept, seen = [], set()
    for item in items:
        key = tuple(sorted((str(name), str(field)) for name, field in item.items()))
        if key not in seen:
            seen.add(key)
            kept.append(item)
    return kept
