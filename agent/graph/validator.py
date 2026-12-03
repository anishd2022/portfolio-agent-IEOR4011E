"""The validator: checks every subagent result, then asks for one more round or lets the compiler write.

validate(state) -> {"feedback": [...], "revisions": n + 1, "validation": {...}}   one more round
validate(state) -> {"feedback": [], "validation": {...}}                          compiler writes the answer

Code checks run first. The content judge runs only when those checks produced no feedback.
It is one model call with no tools. VALIDATOR_JUDGE=off skips it. The judge does not write
the answer. A problem becomes "recheck <agent>: ...", the same shape the code checks use.

  format     the result has text, rows, passages, citations and gaps of the right types
  empty      the agent returned no text and no rows
  numbers    every number in the agent's text appears in its own rows, passages or citations,
             in the question, or in the task it was given (loop.unknown_numbers does the matching)
  citations  an agent that returned rows also returned at least one citation
  as_of      no row is dated after the question's as-of date (a look-ahead leak)
  gaps       a gap another agent can fill goes back to the coordinator, unless that agent already
             answered in this run; one nobody can fill goes in the notes
  handoff    the question still needs a price multiple, and either its filing figure is already
             in hand or Fundamental ran without returning one. The coordinator then runs the
             next agent. A question that does not ask for that multiple is not a handoff.
  content    the judge says the result does not answer its task
  warnings   data warnings an agent attached to its rows (stale prices, holes) are passed on

A failed check that another round could fix becomes feedback for the coordinator, which
re-plans and may call several agents. After MAX_REVISIONS rounds, or when the coordinator
has already replied, feedback is empty and the notes say what is still missing. The compiler
writes the answer. This module never fetches data and never does arithmetic.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Callable

from agent.contract import Result
from agent.graph.handoff import next_tasks
from agent.graph.nodes import result_dict
from agent.graph.state import GAP_OWNER, MAX_REVISIONS, PipelineState
from agent.loop import unknown_numbers

REQUIRED = {"text": str, "rows": list, "passages": list, "citations": list, "gaps": list}
# Row fields that say when the data was known. A value after as_of is a look-ahead leak.
DATED_FIELDS = ("end", "date", "filing_date", "release_date", "observation_date")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_LABELS = {"fundamental": "Filings", "macro": "Economy", "quant": "Market data"}
_PROMPT = Path(__file__).resolve().parent / "validator_prompt.md"
_AGENTS = ("fundamental", "macro", "quant")

# (question, plan, results) -> {"pass": bool, "problems": [...]} or a JSON string of that shape
Judge = Callable[[str, list, dict], dict | str]


def validate(state: PipelineState, judge: Judge | None = None) -> dict:
    question = state.get("question") or ""
    as_of = _day(state.get("as_of")) or date.today().isoformat()
    results = {name: _as_dict(value) for name, value in (state.get("results") or {}).items()}
    revisions = int(state.get("revisions") or 0)
    context = _context(question, as_of, state.get("plan") or [])

    checks: list[dict] = []
    feedback: list[str] = []
    missing: list[str] = []
    answered = _answered(results)
    for name, result in results.items():
        agent_checks, agent_feedback, agent_missing = _check_agent(name, result, as_of, context, answered)
        checks.extend(agent_checks)
        feedback.extend(agent_feedback)
        missing.extend(agent_missing)

    if not results:
        checks.append(_check("pipeline", "results", "fail", "no subagent returned a result"))

    for task in next_tasks(question, results, state.get("plan") or []):
        feedback.append(task["feedback"])
        checks.append(_check("pipeline", "handoff", "fail", task["feedback"]))

    if not feedback:
        content_checks, content_feedback = _content(question, state.get("plan") or [], results, judge)
        checks.extend(content_checks)
        feedback.extend(content_feedback)

    coordinator_note = state.get("reply") if revisions else None
    can_revise = revisions < MAX_REVISIONS and not coordinator_note
    feedback = _unique(feedback)
    report = _report(state, revisions, checks, feedback if can_revise else [])

    if feedback and can_revise:
        report["verdict"] = "revise"
        return {"feedback": feedback, "revisions": revisions + 1, "validation": report}

    notes = _unique(missing + ([coordinator_note] if coordinator_note else []))
    if feedback:  # out of rounds: the compiler still writes, and the notes say what was not delivered
        notes = _unique(notes + [_unfilled(item) for item in feedback])
    report["verdict"] = _verdict(checks, notes)
    report["notes"] = notes
    return {"feedback": [], "validation": report}


def make_validator(judge: Judge | None = None):
    """The node the graph calls. judge=None reads VALIDATOR_JUDGE once per call."""

    def node(state: PipelineState) -> dict:
        return validate(state, judge if judge is not None else _env_judge())

    node.__name__ = "validate"
    return node


# ---------------------------------------------------------------- checks


def _answered(results: dict[str, dict]) -> set[str]:
    """Agents that already returned text or rows in this run (and did not fail)."""
    done = set()
    for name, result in results.items():
        gaps = result.get("gaps") if isinstance(result.get("gaps"), list) else []
        if any(isinstance(gap, dict) and gap.get("kind") == "agent_error" for gap in gaps):
            continue
        text = result.get("text") if isinstance(result.get("text"), str) else ""
        if text.strip() or result.get("rows"):
            done.add(name)
    return done


def _check_agent(name: str, result: dict, as_of: str, context: str, answered: set[str] = frozenset()):
    checks, feedback, missing = [], [], []

    broken = [key for key, kind in REQUIRED.items() if not isinstance(result.get(key), kind)]
    if broken:
        checks.append(_check(name, "format", "fail", "missing or wrong type: " + ", ".join(broken)))
        feedback.append(f"recheck {name}: its result was malformed ({', '.join(broken)}); answer its task again")
        return checks, feedback, missing
    checks.append(_check(name, "format", "pass"))

    text, rows = result["text"].strip(), result["rows"]
    gaps = result["gaps"]
    errored = any(gap.get("kind") == "agent_error" for gap in gaps)
    if not text and rows and not errored:  # the answer only reads text, so the rows would be lost
        checks.append(_check(name, "empty", "fail", f"{len(rows)} rows and no text"))
        feedback.append(f"recheck {name}: it returned data but no answer text; answer its task again and state its findings")
    elif not text and not rows and not errored:
        checks.append(_check(name, "empty", "fail", "no text and no rows"))
        feedback.append(f"recheck {name}: it returned nothing; answer its task again")
    else:
        checks.append(_check(name, "empty", "pass"))

    untraced = _untraced(text, result, context)
    if untraced:
        shown = ", ".join(untraced[:6])
        checks.append(_check(name, "numbers", "fail", f"not in any tool result: {shown}"))
        feedback.append(
            f"recheck {name}: the numbers {shown} are not in its tool results; "
            "answer the same task again using only numbers its tools return"
        )
    else:
        checks.append(_check(name, "numbers", "pass"))

    if rows and not result["citations"]:
        checks.append(_check(name, "citations", "fail", f"{len(rows)} rows and no citation"))
        feedback.append(f"recheck {name}: it returned rows with no citation; cite the source of each figure")
    else:
        checks.append(_check(name, "citations", "pass"))

    leaks = _leaks(rows, as_of)
    if leaks:
        checks.append(_check(name, "as_of", "fail", f"{len(leaks)} rows dated after {as_of}: " + ", ".join(leaks[:3])))
        feedback.append(f"recheck {name}: some rows are dated after the as-of date {as_of}; use data up to {as_of} only")
    else:
        checks.append(_check(name, "as_of", "pass"))

    for gap in gaps:
        kind, what = gap.get("kind", ""), gap.get("name", "")
        owner = GAP_OWNER.get(kind)
        if owner and owner != name and owner in answered:
            # The owner already ran in this run; sending the gap back would only repeat it.
            checks.append(_check(name, "gaps", "note", f"{kind}: {what} (filled by {owner} in this run)"))
        elif owner and owner != name:
            checks.append(_check(name, "gaps", "fail", f"{kind}: {what} (for {owner})"))
            feedback.append(f"{kind}: {what} (asked for by {name})")
        elif owner == name:
            checks.append(_check(name, "gaps", "note", f"{kind}: {what} is its own data and was not found"))
            missing.append(f"{_LABELS.get(name, name)}: {what} was not found.")
        else:
            checks.append(_check(name, "gaps", "note", f"{kind}: {what}"))
            missing.append(_unfillable(name, kind, what))
    if not gaps:
        checks.append(_check(name, "gaps", "pass"))

    warned = _row_warnings(rows)
    for warning in warned:
        checks.append(_check(name, "warnings", "note", warning))
        missing.append(f"{_LABELS.get(name, name)} data warning: {warning}")
    return checks, feedback, missing


def _untraced(text: str, result: dict, context: str) -> list[str]:
    records = [result.get("rows"), result.get("passages"), result.get("citations"), context]
    return [token for token in unknown_numbers(text, records) if not _trivial(token, text)]


def _trivial(token: str, text: str) -> bool:
    """A list number, a small count, or a year: matching these would be noise, not a check.

    A percent or a dollar amount is never trivial, however small: "about 12%" is a claim.
    """
    plain = token.replace(",", "")
    if "." in plain:
        return False
    escaped = re.escape(token)
    if re.search(rf"\$\s*{escaped}(?![\d.,])|(?<![\d.,]){escaped}\s*(%|percent|bp\b|basis)", text):
        return False
    value = int(plain)
    return value <= 12 or 1990 <= value <= 2100


def _leaks(rows: list[dict], as_of: str) -> list[str]:
    found = []
    for row in rows:
        for field in DATED_FIELDS:
            day = _day(row.get(field))
            if day and day > as_of:
                found.append(f"{row.get('ticker') or row.get('series') or row.get('metric') or '?'} {field}={day}")
                break
    return found


def _row_warnings(rows: list[dict]) -> list[str]:
    seen = []
    for row in rows:
        for warning in row.get("warnings") or ():
            text = str(warning)
            if text not in seen:
                seen.append(text)
    return seen


# ---------------------------------------------------------------- content


def _content(question: str, plan: list, results: dict, judge: Judge | None):
    """The content judge. Code failures skip it. Off, or an unreadable reply, does not open a round."""
    if judge is None:
        judge = _env_judge()
    if judge is None:
        return [], []
    try:
        raw = judge(question, plan, results)
    except Exception as exc:
        return [_check("pipeline", "content", "note", f"judge error: {type(exc).__name__}: {exc}")], []
    try:
        data = raw if isinstance(raw, dict) else _load_json(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return [_check("pipeline", "content", "note", "content judge could not be read")], []
    if not isinstance(data, dict) or data.get("pass") is True:
        return [_check("pipeline", "content", "pass")], []
    checks, feedback = [], []
    for item in data.get("problems") or []:
        if not isinstance(item, dict):
            continue
        agent = item.get("agent")
        problem = str(item.get("problem") or "").strip()
        if agent not in _AGENTS or not problem:
            continue
        checks.append(_check(agent, "content", "fail", problem))
        feedback.append(f"recheck {agent}: {problem}")
    if not feedback:
        return [_check("pipeline", "content", "pass")], []
    return checks, feedback


def _env_judge() -> Judge | None:
    """On unless VALIDATOR_JUDGE is off (tests, offline runs)."""
    if os.environ.get("VALIDATOR_JUDGE", "").strip().lower() in ("off", "0", "false"):
        return None
    return model_judge()


def model_judge(model=None) -> Judge:
    """Ask the chat model whether each raw result answers the task it was given."""

    def judge(question: str, plan: list, results: dict) -> str:
        from agent.loop import live_model

        chat = model or live_model()
        messages = [
            {"role": "system", "content": _PROMPT.read_text(encoding="utf-8")},
            {"role": "user", "content": _judge_message(question, plan, results)},
        ]
        return chat.complete(messages, []).text or ""

    return judge


def _judge_message(question: str, plan: list, results: dict) -> str:
    tasks = []
    for task in plan:
        if not isinstance(task, dict):
            continue
        tickers = ", ".join(task.get("tickers") or []) or "none"
        tasks.append(f"[{task.get('agent')}] {task.get('question', '')} | tickers: {tickers}")
    blocks = []
    for name, result in results.items():
        lines = [f"[{name}]", str(result.get("text") or "")]
        for gap in result.get("gaps") or []:
            if isinstance(gap, dict):
                lines.append(f"gap {gap.get('kind')}: {gap.get('name')}")
        for row in result.get("rows") or []:
            if not isinstance(row, dict):
                continue
            bits = [
                f"{key}={row[key]}"
                for key in ("ticker", "concept", "metric", "value", "display")
                if row.get(key) not in (None, "")
            ]
            if bits:
                lines.append("row " + ", ".join(bits))
        blocks.append("\n".join(lines))
    return (
        f"Question: {question}\n\n"
        f"Tasks:\n" + ("\n".join(tasks) or "none") + "\n\n"
        f"Results:\n" + ("\n\n".join(blocks) or "none")
    )


def _load_json(raw: str) -> dict:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    data = json.loads(text)
    if not isinstance(data, dict):
        raise TypeError("judge reply was not an object")
    return data


# ---------------------------------------------------------------- helpers


def _context(question: str, as_of: str, plan: list[dict]) -> str:
    tasks = " ".join(str(task.get("question", "")) for task in plan if isinstance(task, dict))
    return f"{question} {as_of} {tasks}"


def _report(state: PipelineState, revisions: int, checks: list[dict], feedback: list[str]) -> dict:
    earlier = (state.get("validation") or {}).get("rounds") or []
    failed = sum(1 for check in checks if check["status"] == "fail")
    this_round = {"round": revisions, "checks": checks, "failed": failed, "feedback": feedback}
    return {"rounds": [*earlier, this_round], "checks": checks, "revisions": revisions}


def _verdict(checks: list[dict], notes: list[str]) -> str:
    if any(check["status"] == "fail" for check in checks):
        return "answered_with_failures"
    return "answered_with_notes" if notes else "pass"


def _check(agent: str, name: str, status: str, detail: str = "") -> dict:
    return {"agent": agent, "check": name, "status": status, "detail": detail}


def _unfillable(agent: str, kind: str, what: str) -> str:
    if kind == "user_input":
        return f"Needs from you: {what}."
    if kind == "agent_error":
        return f"The {what or agent} agent failed, so its part is not answered."
    if kind == "not_disclosed":
        return f"Not disclosed in the filings: {what}."
    return f"{kind}: {what}"


def _unfilled(item: str) -> str:
    if item.startswith("recheck "):
        agent, _, reason = item[len("recheck "):].partition(": ")
        return f"{_LABELS.get(agent, agent)} could not be fully checked: {reason.split(';')[0]}."
    return f"Not filled after {MAX_REVISIONS} rounds: {item}."


def _as_dict(value) -> dict:
    if isinstance(value, Result):
        return result_dict(value)
    return value if isinstance(value, dict) else {}


def _day(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()[:10]
    text = str(value)
    return text[:10] if _DATE.match(text) else None


def _unique(items: list[str]) -> list[str]:
    out = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out


def _unique_dicts(items: list[dict]) -> list[dict]:
    out, seen = [], set()
    for item in items:
        key = tuple(sorted((k, str(v)) for k, v in item.items()))
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out
