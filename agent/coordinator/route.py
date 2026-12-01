"""Turn one user question into a reply, or one rewritten question per subagent.

resolve() names the tickers first. The model then returns JSON. A ticker it
invents is dropped. Macro is never given tickers. This module does not call
handle() on Fundamental, Macro, or Quant.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from agent.contract import Result
from agent.coordinator.resolve import resolve, soft_names

AGENTS = ("fundamental", "macro", "quant")
_PROMPT = Path(__file__).resolve().parent / "prompt.md"
_INVESTMENT_REVIEW_PLAYBOOK = Path(__file__).resolve().parent / "investment_review_playbook.md"
_UNREADABLE = "The route could not be read."
_UNROUTED = "The question could not be routed."


@dataclass(frozen=True)
class Task:
    agent: str
    question: str
    tickers: tuple[str, ...]

    def as_dict(self) -> dict:
        return {"agent": self.agent, "question": self.question, "tickers": list(self.tickers)}


@dataclass(frozen=True)
class Route:
    reply: str | None
    plan: tuple[Task, ...]
    as_of: str


def route(
    question: str,
    *,
    as_of: str | None = None,
    feedback=(),
    results=None,
    history=(),
    model=None,
) -> Route:
    """Plan the question. An empty question, or a reply from the model, calls no subagent.

    history is the earlier turns of this chat. results is only the current
    question's revision digest, never the previous question's answer.
    """
    question = (question or "").strip()
    as_of = as_of or date.today().isoformat()
    if not question:
        return Route("Ask a finance question.", (), as_of)

    found = resolve(question)
    earlier = _earlier(found.symbols, history)
    # A question that names its own companies is only about those companies.
    # Earlier symbols are for a follow-up that names none, such as "decide for yourself".
    allowed = set(found.symbols) if found.symbols else {symbol for _, symbol in earlier}
    message = _user_message(question, as_of, found, earlier, history, feedback, results or {})
    model = model or _live()
    turn = model.complete(
        [
            {"role": "system", "content": _system_prompt(question, found.symbols)},
            {"role": "user", "content": message},
        ],
        [],
    )
    reply, tasks = _parse(turn.text, allowed)
    return Route(reply, tuple(tasks), as_of)


def _system_prompt(question: str, symbols: set[str]) -> str:
    prompt = _PROMPT.read_text(encoding="utf-8")
    if _uses_investment_review(question, symbols):
        prompt += "\n\n" + _INVESTMENT_REVIEW_PLAYBOOK.read_text(encoding="utf-8")
    return prompt


def _uses_investment_review(question: str, symbols: set[str]) -> bool:
    """Load the playbook for issuer comparisons and multi-dimensional reviews."""

    if not symbols:
        return False
    text = question.lower()
    review_terms = (
        "investment", "investor", "defensive", "risk-return", "risk return",
        "risk and return", "resilien", "rate-sensitive", "rate sensitive",
        "assess", "evaluate", "100bp", "100 bp", "100 basis points", "bps",
        "rate shock", "rates rise", "yields rise",
        "buy or sell", "should i buy", "should i sell",
    )
    comparison_terms = ("compare", "versus", " vs ", "which is better", "which is more")
    return any(term in text for term in review_terms) or (
        len(symbols) > 1 and any(term in text for term in comparison_terms)
    )


def remember(history, question: str, reply: str | None, agents) -> list[dict]:
    """Append this turn. The next turn can read it. The list is the whole thread."""
    clipped = {}
    for name, value in (agents or {}).items():
        text = value if isinstance(value, str) else _view(value).get("text", "")
        clipped[name] = _clip(text)
    return [
        *list(history or ()),
        {"question": question, "reply": reply, "agents": clipped},
    ]


def _live():
    from agent.loop import live_model

    return live_model()


def _earlier(current: set[str], history) -> tuple[tuple[str, str], ...]:
    """Symbols named in earlier user questions, including a lowercase company name."""
    pairs = []
    seen = set(current)
    for turn in history or []:
        text = (turn.get("question") or "") if isinstance(turn, dict) else ""
        for surface, symbol in (*resolve(text).pairs, *soft_names(text)):
            if symbol in seen:
                continue
            seen.add(symbol)
            pairs.append((surface, symbol))
    return tuple(pairs)


def _user_message(question: str, as_of: str, found, earlier, history, feedback, results: dict) -> str:
    unresolved = ", ".join(found.unresolved) or "none"
    uncovered = ", ".join(getattr(found, "unsupported", ())) or "none"
    notes = "; ".join(str(item) for item in feedback) or "none"
    return (
        f"Question: {question}\n"
        f"as_of: {as_of}\n"
        f"Resolved: {_show_pairs(found.pairs)}\n"
        f"Earlier: {_show_pairs(earlier)}\n"
        f"Unresolved: {unresolved}\n"
        f"Not covered: {uncovered}\n"
        f"Conversation:\n{_conversation(history)}\n"
        f"Feedback: {notes}\n"
        f"Prior results: {_digest(results)}"
    )


def _show_pairs(pairs) -> str:
    if not pairs:
        return "none"
    shown = []
    for surface, symbol in pairs:
        shown.append(symbol if surface == symbol else f'{symbol} (from "{surface}")')
    return ", ".join(shown)


def _conversation(history) -> str:
    if not history:
        return "none"
    blocks = []
    for turn in history:
        if not isinstance(turn, dict):
            continue
        lines = [f"User: {turn.get('question', '')}"]
        if turn.get("reply"):
            lines.append(f"Coordinator: {turn['reply']}")
        for name, text in (turn.get("agents") or {}).items():
            lines.append(f"{name}: {text}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) or "none"


def _clip(text: str, limit: int = 1500) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def _digest(results: dict) -> str:
    if not results:
        return "none"
    blocks = []
    for name, result in results.items():
        view = _view(result)
        lines = [f"[{name}] {view.get('text', '')}"]
        for gap in view.get("gaps") or []:
            lines.append(f"gap {gap['kind']}: {gap['name']}")
        for row in view.get("rows") or []:
            bits = [
                f"{key}={row[key]}"
                for key in ("ticker", "concept", "metric", "value", "display")
                if row.get(key) not in (None, "")
            ]
            if bits:
                lines.append("row " + ", ".join(bits))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _view(result: Result | dict) -> dict:
    if isinstance(result, Result):
        return {
            "text": result.text,
            "rows": [dict(row) for row in result.rows],
            "gaps": [{"kind": gap.kind, "name": gap.name} for gap in result.gaps],
        }
    return result


def _parse(raw: str, allowed: set[str]) -> tuple[str | None, list[Task]]:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _UNREADABLE, []
    if not isinstance(data, dict):
        return _UNREADABLE, []
    reply = data.get("reply")
    if reply:
        return str(reply), []

    plan = []
    for task in data.get("plan") or []:
        if not isinstance(task, dict):
            continue
        agent = task.get("agent")
        question = str(task.get("question") or "").strip()
        if agent not in AGENTS or not question:
            continue
        tickers = task.get("tickers") or []
        if not isinstance(tickers, list):
            tickers = []
        if agent == "macro":
            tickers = []
        else:
            tickers = [str(ticker) for ticker in tickers if str(ticker) in allowed]
            if not tickers:
                continue
        plan.append(Task(agent, question, tuple(tickers)))
    plan = [
        Task(item["agent"], item["question"], tuple(item["tickers"]))
        for item in collapse_plan([task.as_dict() for task in plan])
    ]
    if not plan:
        return _UNROUTED, []
    return None, plan


def collapse_plan(tasks: list[dict]) -> list[dict]:
    """One entry per agent. A second entry joins that agent's question and tickers.

    The pipeline keeps one result per agent, so two fundamental tasks would keep
    only the later company's answer. One task with both tickers is the shape
    handle() already accepts.
    """
    order: list[str] = []
    kept: dict[str, dict] = {}
    for task in tasks:
        if not isinstance(task, dict):
            continue
        agent = task.get("agent")
        question = str(task.get("question") or "").strip()
        if agent not in AGENTS or not question:
            continue
        tickers = [str(ticker) for ticker in (task.get("tickers") or []) if str(ticker)]
        if agent not in kept:
            order.append(agent)
            kept[agent] = {"agent": agent, "question": question, "tickers": tickers}
            continue
        current = kept[agent]
        current["question"] = _join_questions(current["question"], question)
        for ticker in tickers:
            if ticker not in current["tickers"]:
                current["tickers"].append(ticker)
    return [kept[name] for name in order]


def _join_questions(left: str, right: str) -> str:
    if not right or right == left or right in left:
        return left
    if left in right:
        return right
    return f"{left} {right}"
