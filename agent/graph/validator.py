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
  gaps       a gap another agent can fill goes back to the coordinator, unless that agent already
             answered in this run; one nobody can fill
             goes in the notes
  warnings   data warnings an agent attached to its rows (stale prices, holes) are passed on

A failed check that another round could fix becomes feedback for the coordinator, which
re-plans and may call several agents. After MAX_REVISIONS rounds the answer is written
from what is there: a sentence whose number no tool returned is dropped. What is still missing
goes in validation["notes"], not in the answer text. The validator never fetches data and never
does arithmetic.

The answer is one consolidated reply to the question, written by the chat model from the agents'
checked text, their citations, and the notes on what is missing (it mentions a note only when it
matters for the answer). Every number in the draft must be
in the results; a draft that fails is sent back with the bad numbers, up to COMPOSE_RETRIES times,
and then the agents' own text is stitched together instead. A composer error or empty draft also
falls back to the stitched text. VALIDATOR_COMPOSE=stitch (or off) skips the model call.
validation["answer"] records which answer was used and every rejected number.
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
# How many times a composed draft with an unchecked number is sent back before the stitched text is used.
COMPOSE_RETRIES = 2

# (question, checked text per agent, citations per agent, notes, numbers rejected last attempt) -> draft
Composer = Callable[[str, dict[str, str], dict[str, list[dict]], list[str], list[str]], str]


def validate(state: PipelineState, compose: Composer | None = None) -> dict:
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

    coordinator_note = state.get("reply") if revisions else None
    can_revise = revisions < MAX_REVISIONS and not coordinator_note
    feedback = _unique(feedback)
    report = _report(state, revisions, checks, feedback if can_revise else [])

    if feedback and can_revise:
        report["verdict"] = "revise"
        return {"feedback": feedback, "revisions": revisions + 1, "validation": report}

    kept, rows, citations, sources, dropped = _checked(results, context)
    notes = _unique(missing + ([coordinator_note] if coordinator_note else []))
    if feedback:  # out of rounds: say what was asked for and not delivered
        notes = _unique(notes + [_unfilled(item) for item in feedback])
    if dropped:
        notes.append(
            f"Left out {dropped} statement{'s' if dropped != 1 else ''} with a number no tool returned."
        )
    answer, composed = _compose_answer(question, kept, rows, citations, sources, notes, context, compose)
    report["verdict"] = _verdict(checks, notes)
    report["notes"] = notes  # for debugging and evals; not appended to the answer
    report["answer"] = composed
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


# ---------------------------------------------------------------- the answer


def _checked(results: dict[str, dict], context: str):
    """Each agent's text minus sentences with an untraced number, plus its rows and citations."""
    kept: dict[str, str] = {}
    sources: dict[str, list[dict]] = {}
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
        cited = _unique_dicts([c for c in result.get("citations") or [] if isinstance(c, dict)])
        if cited:
            sources[name] = cited
        citations.extend(cited)
    return kept, rows, _unique_dicts(citations), sources, dropped


def _compose_answer(question, kept, rows, citations, sources, notes, context, compose: Composer | None):
    """The composed draft if every number in it checks out within the retries, else the stitched text."""
    stitched = _stitch(kept) if kept else "No subagent returned an answer that could be checked."
    record = {"source": "stitched", "attempts": 0, "rejected": [], "error": None}
    if not compose or not kept:
        return stitched, record
    evidence = {"rows": rows, "passages": [], "citations": citations}
    check_context = " ".join([context, *kept.values(), *notes])
    rejected: list[str] = []
    for _ in range(1 + COMPOSE_RETRIES):
        record["attempts"] += 1
        try:
            draft = (compose(question, kept, sources, notes, rejected) or "").strip()
        except Exception as exc:  # a composer failure keeps the stitched answer
            record["error"] = f"{type(exc).__name__}: {exc}"
            return stitched, record
        if not draft:
            record["error"] = "empty draft"
            return stitched, record
        rejected = _untraced(draft, evidence, check_context)
        if not rejected:
            record["source"] = "composed"
            return draft, record
        record["rejected"].append(rejected)
    return stitched, record


def _stitch(kept: dict[str, str]) -> str:
    if len(kept) == 1:
        return next(iter(kept.values()))
    return "\n\n".join(f"{_LABELS.get(name, name)}: {text}" for name, text in kept.items())


def _env_composer() -> Composer | None:
    """On unless VALIDATOR_COMPOSE is stitch or off (tests, offline runs)."""
    if os.environ.get("VALIDATOR_COMPOSE", "").strip().lower() in ("stitch", "off"):
        return None
    return model_composer()


_COMPOSE_SYSTEM = (
    "You write the final answer to a finance question from checked findings by several analysts. "
    "Open with the direct answer to the question in one or two sentences, then give the supporting "
    "points grouped by topic, not by analyst. Answer using all the analysts' findings together: when "
    "the question relates two things (for example fundamentals and a stock's return), say how the "
    "findings on one bear on the other, using figures that are in the findings. Leave out details that "
    "do not help answer the question. Use only the findings. Copy every number exactly as "
    "written there, including its unit: do not turn '45,684 million' into '$45.7 billion', and do not "
    "round, convert or compute. Cite each figure with its short reference from the Sources list, "
    "written exactly as given: a filing in parentheses, e.g. '(MSFT 10-K FY26)', and a price or economic "
    "series in words, e.g. 'based on the MSFT price series dated 2026-11-16'. When a later figure comes "
    "from the same filing, write '(same filing)'. Never write accession numbers, snapshot ids, filing "
    "dates or other identifiers, even if the findings contain them. "
    "Mention an item from the notes only if the user explicitly asked for it or the answer cannot be "
    "given without it (for example, something the user must provide), in one short sentence; "
    "otherwise leave the notes out. Do not add facts, forecasts or advice; label any opinion "
    "as an opinion. Keep it under 200 words."
)


def model_composer(model=None) -> Composer:
    """Ask the chat model (the same one the agents use) for one answer built from the checked texts."""

    def compose(question, kept, sources, notes, rejected) -> str:
        from agent.loop import live_model

        chat = model or live_model()
        findings = "\n\n".join(f"[{name}]\n{text}" for name, text in kept.items())
        parts = [f"Question: {question}", f"Findings:\n{findings}"]
        lines = _unique([f"[{name}] {_source_line(c)}" for name, cited in sources.items() for c in cited])
        if lines:
            parts.append("Sources:\n" + "\n".join(lines[:30]))
        if notes:
            parts.append("Notes (missing or unchecked):\n" + "\n".join(f"- {note}" for note in notes))
        if rejected:
            parts.append(
                f"Your last draft used numbers that are not in the findings: {', '.join(rejected)}. "
                "Rewrite the answer without them."
            )
        messages = [{"role": "system", "content": _COMPOSE_SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]
        return chat.complete(messages, []).text or ""

    return compose


def _source_line(citation: dict) -> str:
    """The short reference the answer cites: no accession numbers or snapshot ids.

    A filing carries its own label ("MSFT 10-K FY26"); a price or FRED series is named with its date.
    """
    if citation.get("label"):
        return str(citation["label"])
    ticker, day = citation.get("ticker") or "", citation.get("date") or ""
    dated = f" dated {day}" if day else ""
    if citation.get("source") == "price":
        return f"{ticker} price series{dated}"
    if citation.get("source") == "fred":
        return f"FRED {ticker} series{dated}"
    return f"{ticker} {citation.get('form') or citation.get('source') or ''}".strip()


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
