"""The compiler: write the one answer after the validator has stopped checking.

compile(state) -> {"answer": str, "answer_rows": [...], "citations": [...], "feedback": [], "validation": {...}}

It does not send work back to the coordinator. A draft whose number is not in the findings
is sent back to this model, up to COMPOSE_RETRIES times, and then the agents' own text is
stitched. VALIDATOR_COMPOSE=stitch (or off) skips the model call. The system prompt is
compiler_prompt.md. The original question is the first line of the user message.
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path
from typing import Callable

from agent.graph.state import PipelineState
from agent.graph.validator import (
    _LABELS,
    _as_dict,
    _context,
    _unique,
    _unique_dicts,
    _untraced,
)

_PROMPT = Path(__file__).resolve().parent / "compiler_prompt.md"
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[\"'])")
COMPOSE_RETRIES = 2

# (question, checked text per agent, citations per agent, notes, numbers rejected last attempt) -> draft
Composer = Callable[[str, dict[str, str], dict[str, list[dict]], list[str], list[str]], str]


def compile(state: PipelineState, compose: Composer | None = None) -> dict:
    question = state.get("question") or ""
    as_of = state.get("as_of") or date.today().isoformat()
    plan = state.get("plan") or []
    results = {name: _as_dict(value) for name, value in (state.get("results") or {}).items()}
    context = _context(question, as_of, plan)
    report = dict(state.get("validation") or {})
    notes = list(report.get("notes") or [])

    kept, rows, citations, sources, dropped = _checked(results, context)
    if dropped:
        notes.append(
            f"Left out {dropped} statement{'s' if dropped != 1 else ''} with a number no tool returned."
        )
    answer, composed = _compose_answer(
        question, kept, rows, citations, sources, notes, context, compose if compose is not None else _env_composer()
    )
    report["notes"] = notes
    report["answer"] = composed
    return {
        "answer": answer,
        "answer_rows": rows,
        "citations": citations,
        "feedback": [],
        "validation": report,
    }


def make_compiler(compose: Composer | None = None):
    """The node the graph calls. compose=None reads VALIDATOR_COMPOSE once per call."""

    def node(state: PipelineState) -> dict:
        return compile(state, compose if compose is not None else _env_composer())

    node.__name__ = "compile"
    return node


def _checked(results: dict[str, dict], context: str):
    """Each agent's text minus sentences with an untraced number, plus its rows and citations."""
    kept: dict[str, str] = {}
    sources: dict[str, list[dict]] = {}
    dropped = 0
    rows: list[dict] = []
    citations: list[dict] = []
    for name, result in results.items():
        text = (result.get("text") or "").strip() if isinstance(result.get("text"), str) else ""
        sentences = [sentence for sentence in _SENTENCE.split(text) if sentence.strip()]
        good = [sentence for sentence in sentences if not _untraced(sentence, result, context)]
        dropped += len(sentences) - len(good)
        if good:
            kept[name] = " ".join(good)
        rows.extend(dict(row, agent=name) for row in result.get("rows") or [] if isinstance(row, dict))
        cited = _unique_dicts([item for item in result.get("citations") or [] if isinstance(item, dict)])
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
        except Exception as exc:  # a compiler failure keeps the stitched answer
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


def model_composer(model=None) -> Composer:
    """Ask the chat model (the same one the agents use) for one answer built from the checked texts."""

    def compose(question, kept, sources, notes, rejected) -> str:
        from agent.loop import live_model

        chat = model or live_model()
        findings = "\n\n".join(f"[{name}]\n{text}" for name, text in kept.items())
        parts = [f"Question: {question}", f"Findings:\n{findings}"]
        lines = _unique([f"[{name}] {_source_line(item)}" for name, cited in sources.items() for item in cited])
        if lines:
            parts.append("Sources:\n" + "\n".join(lines[:30]))
        if notes:
            parts.append("Notes (missing or unchecked):\n" + "\n".join(f"- {note}" for note in notes))
        if rejected:
            parts.append(
                f"Your last draft used numbers that are not in the findings: {', '.join(rejected)}. "
                "Rewrite the answer without them."
            )
        messages = [
            {"role": "system", "content": _PROMPT.read_text(encoding="utf-8")},
            {"role": "user", "content": "\n\n".join(parts)},
        ]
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
