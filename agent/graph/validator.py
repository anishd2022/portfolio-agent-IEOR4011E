"""The validator: checks every subagent result, then writes the answer or asks for one more round.

validate(state) -> {"answer": str, "answer_rows": [...], "citations": [...], "validation": {...}}   finish
validate(state) -> {"feedback": [...], "revisions": n + 1, "validation": {...}}                    one more round

The checks are code, not a model, so the same results always get the same verdict:

  format     the result has text, rows, passages, citations and gaps of the right types
  empty      the agent returned no text and no rows
  numbers    every number in the agent's text appears in its own rows, passages or citations,
             in the question, or in the task it was given (loop.unknown_numbers does the matching)
  citations  an agent that returned rows also returned at least one citation
  as_of      no row is dated after the question's as-of date (a look-ahead leak)
  gaps       a gap another agent can fill goes back to the coordinator; one nobody can fill
             is said in the answer
  warnings   data warnings an agent attached to its rows (stale prices, holes) are passed on

A failed check that another round could fix becomes feedback for the coordinator, which
re-plans and may call several agents. After MAX_REVISIONS rounds the answer is written
from what is there: a sentence whose number no tool returned is dropped, and what is still
missing is said. The validator never fetches data and never does arithmetic.

The answer is stitched from the agents' own text by default. Set VALIDATOR_COMPOSE=model to
have the chat model write one combined answer instead; that draft is used only if every number
in it is in the results, otherwise the stitched answer is kept.
"""

from __future__ import annotations

import os
import re
from datetime import date
from typing import Callable

from agent.contract import Result
from agent.graph.nodes import result_dict
from agent.graph.state import GAP_OWNER, MAX_REVISIONS, PipelineState
from agent.loop import unknown_numbers

REQUIRED = {"text": str, "rows": list, "passages": list, "citations": list, "gaps": list}
# Row fields that say when the data was known. A value after as_of is a look-ahead leak.
DATED_FIELDS = ("end", "date", "filing_date", "release_date", "observation_date")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[\"'])")
_LABELS = {"fundamental": "Filings", "macro": "Economy", "quant": "Market data"}

Composer = Callable[[str, dict[str, str], list[dict]], str]


def validate(state: PipelineState, compose: Composer | None = None) -> dict:
    question = state.get("question") or ""
    as_of = _day(state.get("as_of")) or date.today().isoformat()
    results = {name: _as_dict(value) for name, value in (state.get("results") or {}).items()}
    revisions = int(state.get("revisions") or 0)
    context = _context(question, as_of, state.get("plan") or [])

    checks: list[dict] = []
    feedback: list[str] = []
    missing: list[str] = []
    for name, result in results.items():
        agent_checks, agent_feedback, agent_missing = _check_agent(name, result, as_of, context)
        checks.extend(agent_checks)
        feedback.extend(agent_feedback)
        missing.extend(agent_missing)

    if not results:
        checks.append(_check("pipeline", "results", "fail", "no subagent returned a result"))

    coordinator_note = state.get("reply") if revisions else None
    can_revise = revisions < MAX_REVISIONS and not coordinator_note
    feedback = _unique(feedback)
    report = _report(state, revisions, checks, feedback if can_revise else [])

    if feedback and can_revise:
        report["verdict"] = "revise"
        return {"feedback": feedback, "revisions": revisions + 1, "validation": report}

    answer, rows, citations, dropped = _write(question, results, context, compose)
    notes = _unique(missing + ([coordinator_note] if coordinator_note else []))
    if feedback:  # out of rounds: say what was asked for and not delivered
        notes = _unique(notes + [_unfilled(item) for item in feedback])
    if dropped:
        notes.append(
            f"Left out {dropped} statement{'s' if dropped != 1 else ''} with a number no tool returned."
        )
    if notes:
        answer = answer + "\n\nStill missing or unchecked:\n" + "\n".join(f"- {note}" for note in notes)
    report["verdict"] = _verdict(checks, notes)
    return {
        "answer": answer,
        "answer_rows": rows,
        "citations": citations,
        "feedback": [],
        "validation": report,
    }


def make_validator(compose: Composer | None = None):
    """The node the graph calls. compose=None reads VALIDATOR_COMPOSE once per call."""

    def node(state: PipelineState) -> dict:
        return validate(state, compose if compose is not None else _env_composer())

    node.__name__ = "validate"
    return node


# ---------------------------------------------------------------- checks


def _check_agent(name: str, result: dict, as_of: str, context: str):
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
    if not text and not rows and not errored:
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
        if owner and owner != name:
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


# ---------------------------------------------------------------- the answer


def _write(question: str, results: dict[str, dict], context: str, compose: Composer | None):
    kept: dict[str, str] = {}
    dropped = 0
    rows: list[dict] = []
    citations: list[dict] = []
    for name, result in results.items():
        text = (result.get("text") or "").strip() if isinstance(result.get("text"), str) else ""
        sentences = [s for s in _SENTENCE.split(text) if s.strip()]
        good = [s for s in sentences if not _untraced(s, result, context)]
        dropped += len(sentences) - len(good)
        if good:
            kept[name] = " ".join(good)
        rows.extend(dict(row, agent=name) for row in result.get("rows") or [] if isinstance(row, dict))
        citations.extend(c for c in result.get("citations") or [] if isinstance(c, dict))

    answer = _stitch(kept) if kept else "No subagent returned an answer that could be checked."
    if compose and kept:
        try:
            draft = (compose(question, kept, rows) or "").strip()
        except Exception:  # a composer failure keeps the stitched answer
            draft = ""
        if draft and not _untraced(draft, {"rows": rows, "passages": [], "citations": citations}, context + " " + " ".join(kept.values())):
            answer = draft
    return answer, rows, _unique_dicts(citations), dropped


def _stitch(kept: dict[str, str]) -> str:
    if len(kept) == 1:
        return next(iter(kept.values()))
    return "\n\n".join(f"{_LABELS.get(name, name)}: {text}" for name, text in kept.items())


def _env_composer() -> Composer | None:
    if os.environ.get("VALIDATOR_COMPOSE", "").lower() != "model":
        return None
    return model_composer()


def model_composer(model=None) -> Composer:
    """Ask the chat model to merge the checked texts. Every number must come from them."""

    def compose(question: str, kept: dict[str, str], rows: list[dict]) -> str:
        from agent.loop import live_model

        chat = model or live_model()
        parts = "\n\n".join(f"[{name}]\n{text}" for name, text in kept.items())
        system = (
            "You write the final answer to a finance question from checked findings. "
            "Use only the findings below. Copy every number exactly as written there; "
            "do not round, convert or compute. Do not add facts, forecasts or advice. "
            "Keep it under 200 words."
        )
        user = f"Question: {question}\n\nFindings:\n{parts}"
        turn = chat.complete([{"role": "system", "content": system}, {"role": "user", "content": user}], [])
        return turn.text or ""

    return compose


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
