"""Plan a dependent calculation before any agent runs, then fill it once the figure exists.

A price multiple needs a filing figure and a price. Those belong to different agents,
and the agents in one round cannot see each other. The coordinator writes both steps
up front. The first step fetches the filing figure and runs every other task,
including Quant work that does not need the figure. The later step is only the
multiple: Quant is given the figure and the latest price. That question is not
glued onto the other Quant work, and the routing model is not called again.

P/B and dividend yield are not planned. The filing tools have no line for book value
per share or dividends per share, so there is nothing to hand to Quant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agent.coordinator.resolve import resolve


@dataclass(frozen=True)
class _Need:
    concept: str
    spoken: str
    figure: str
    already: str


def _pe(question: str) -> bool:
    if re.search(
        r"\bp\s*/\s*e\b|price[\s-]*to[\s-]*earnings|price[\s/]+earnings|\bpe\s+ratio\b|earnings\s+multiple",
        question,
        re.I,
    ):
        return True
    has_eps = re.search(r"\beps\b|earnings per share", question, re.I)
    has_price = re.search(r"share price|stock price|current price|latest price", question, re.I)
    combines = re.search(r"\bdivide\b|\bmultiple\b", question, re.I)
    return bool(has_eps and has_price and combines)


def _cap(question: str) -> bool:
    return bool(re.search(r"market\s+cap(?:itali[sz]ation)?\b", question, re.I))


_NEEDS = (
    _Need("eps_diluted", "P/E", "diluted EPS", r"diluted eps|\beps\b"),
    _Need("shares_diluted", "market cap", "diluted shares outstanding", r"diluted shares|shares outstanding"),
)
_ASKED = {"eps_diluted": _pe, "shares_diluted": _cap}

# Sentences about the filing figure or the multiple itself. Everything else Quant
# was asked for stays in the first round, whatever that other work is.
# A return, a risk number, or a basis-point yield shock is Quant's even when the
# routing model left it out of the plan. A rate level or an unemployment rate is not.
_QUANT_WORK = re.compile(
    r"\breturn\b|\bprice\b|volatil|sharpe|drawdown|\bvar\b|cvar|\bbeta\b|correlat|"
    r"\brisk\b|\bportfolio\b|\bweight|\bstress\b|basis\s+points?|\bbp\b|\d+\s*bps?",
    re.I,
)
_DEPENDENT_WORK = re.compile(
    r"\bp\s*/\s*e\b|price[\s-]*to[\s-]*earnings|price[\s/]+earnings|\bpe\b|"
    r"earnings\s+multiple|market\s+cap(?:itali[sz]ation)?|"
    r"diluted\s+eps|\bearnings per share\b|diluted\s+shares|shares outstanding|"
    r"do not (?:compute|look up|calculate)",
    re.I,
)


def split_flow(question: str, plan: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return the first round, and the Quant step that waits on a filing figure.

    Questions that do not ask for a P/E or a market cap keep the plan they were given
    and an empty flow. Quant work that does not need the filing figure stays in the
    first round, on its own question. Only the multiple waits.
    """
    needed = [item for item in _NEEDS if _ASKED[item.concept](question or "")]
    if not needed:
        return plan, []

    now: list[dict] = []
    filing_tickers: list[str] = []
    dependent_tickers: list[str] = []
    for task in plan:
        agent = task.get("agent")
        if agent != "quant":
            now.append(dict(task))
            if agent != "macro":
                _add(filing_tickers, task.get("tickers"))
            continue
        rest = _independent_question(str(task.get("question") or ""))
        if rest:
            kept = dict(task)
            kept["question"] = rest
            now.append(kept)
            continue
        _add(dependent_tickers, task.get("tickers"))

    _ensure_quant(question, now, filing_tickers or dependent_tickers)
    tickers = filing_tickers or dependent_tickers
    if not tickers:
        for task in plan:
            if task.get("agent") != "macro":
                _add(tickers, task.get("tickers"))
    if not tickers:
        return plan, []

    now = _with_fundamental(now, needed, tickers)
    step = {
        "agent": "quant",
        "needs": [
            {"concept": item.concept, "spoken": item.spoken, "figure": item.figure}
            for item in needed
        ],
        "tickers": tickers,
    }
    return now, [step]


def _independent_question(question: str) -> str:
    """The Quant question with the multiple, and only the multiple, taken out."""
    kept = []
    for sentence in re.split(r"(?<=[.?!])\s+|;\s+", question or ""):
        sentence = sentence.strip()
        if not sentence:
            continue
        if not _DEPENDENT_WORK.search(sentence):
            kept.append(sentence.strip(" ."))
            continue
        clauses = [
            clause.strip(" .")
            for clause in re.split(r"\s+\band\b\s+|,\s+", sentence)
            if clause.strip() and not _DEPENDENT_WORK.search(clause)
        ]
        kept.extend(clauses)
    text = ". ".join(part for part in kept if part).strip()
    if not text or text[-1] in ".?":
        return text
    return f"{text}."


def _ensure_quant(question: str, plan: list[dict], fallback: list[str]) -> None:
    """Put Quant on the first round when the question asks it for something and the plan does not.

    The multiple is handled later. Only the clauses that are Quant's work are restored,
    plus a holdings clause so the weights stay attached. Anything else is left for a
    second route, so an unemployment question is not handed to Quant.
    """
    if any(task.get("agent") == "quant" for task in plan):
        return
    names = _names(question)
    parts, holdings = [], []
    for clause in _clauses(question):
        rest = _independent_question(clause)
        if not rest:
            continue
        if _QUANT_WORK.search(rest):
            parts.append(rest)
        elif _tokens(rest) <= names:
            holdings.append(rest)
    if not parts:
        return
    symbols = [symbol for _, symbol in resolve(question).pairs]
    tickers = symbols or list(fallback)
    if not tickers:
        return
    plan.append({"agent": "quant", "question": " ".join([*holdings, *parts]), "tickers": tickers})


def uncovered_clauses(question: str, plan: list[dict], *, deferred: bool) -> list[str]:
    """Clauses of the user question that no task covers.

    The multiple itself is covered when a later step will compute it. A clause that
    only names holdings is context for another task, not its own ask. Matching is by
    the words in the clause, not by a list of macro series or Quant metrics.

    If no clause is covered, the plan is a rewrite of the whole question (a follow-up
    such as "decide for yourself" becomes "NVDA year-to-date return"). Routing the
    leftover again would ask the same question twice.
    """
    clauses = _clauses(question)
    # One clause was routed as a whole. A rewritten task will not reuse its words.
    if len(clauses) < 2:
        return []
    names = _names(question, plan)
    covered = set()
    for task in plan:
        covered |= _tokens(str(task.get("question") or ""))
    missing = []
    covered_any = False
    for clause in clauses:
        piece = clause
        if deferred and _DEPENDENT_WORK.search(clause):
            piece = _independent_question(clause)
            if not piece:
                covered_any = True
                continue
        words = _tokens(piece)
        if not words or words <= names:
            continue
        if words & covered:
            covered_any = True
            continue
        missing.append(piece)
    if not covered_any:
        return []
    return missing


def _clauses(question: str) -> list[str]:
    parts = re.split(r"(?<=[.?!])\s+|;\s+|\s+\band\b\s+|,\s+", question or "")
    return [part.strip(" .?") for part in parts if part.strip(" .?")]


_FILLER = frozenset(
    """
    a an the is are was were be been being of to for and or if in on at by with from
    that this it its what how when where who whom which would should could will just
    than then so not no do does did done has have had having i my me we our you your
    about into over after before too very also only
    """.split()
)


def _tokens(text: str) -> set[str]:
    return {
        word for word in re.findall(r"[a-z0-9]+", text.lower())
        if word not in _FILLER and len(word) > 2
    }


def _names(question: str, plan: list[dict] | None = None) -> set[str]:
    names = set()
    for surface, symbol in resolve(question).pairs:
        names.add(surface.lower())
        names.add(symbol.lower())
    for task in plan or []:
        for ticker in task.get("tickers") or []:
            names.add(str(ticker).lower())
    return names


def _add(tickers: list[str], values) -> None:
    for ticker in values or []:
        text = str(ticker).strip()
        if text and text not in tickers:
            tickers.append(text)


def fill_step(step: dict, results: dict) -> dict | None:
    """The Quant task with every ready filing figure pasted in. None if none are ready."""
    if not isinstance(step, dict) or step.get("agent") != "quant":
        return None
    lines = []
    spoken = []
    tickers: list[str] = []
    allowed = {str(ticker) for ticker in step.get("tickers") or []}
    for need in step.get("needs") or []:
        if not isinstance(need, dict):
            continue
        found = _figures(results, str(need.get("concept") or ""), allowed)
        if not found:
            continue
        spoken.append(str(need.get("spoken") or "multiple"))
        figure = str(need.get("figure") or "filing figure")
        for ticker, text in found:
            if ticker not in tickers:
                tickers.append(ticker)
            lines.append(f"{ticker} {figure} is {text}")
    if not lines:
        return None
    each = " for each ticker" if len(tickers) > 1 else ""
    question = (
        f"{'. '.join(lines)}. Compute the {' and '.join(spoken)}{each} from that figure and the latest price. "
        "Do not look up the filing figure."
    )
    return {"agent": "quant", "question": question, "tickers": tickers}


def _with_fundamental(plan: list[dict], needed: list[_Need], tickers: list[str]) -> list[dict]:
    missing = [item.figure for item in needed if not any(
        re.search(item.already, str(task.get("question") or ""), re.I)
        for task in plan
        if task.get("agent") == "fundamental"
    )]
    names = ", ".join(tickers)
    if not any(task.get("agent") == "fundamental" for task in plan):
        ask = " and ".join(item.figure for item in needed)
        plan.append({
            "agent": "fundamental",
            "question": (
                f"What is {names} {ask} for the latest annual period? "
                "Return the filing figure only. Do not compute a price multiple."
            ),
            "tickers": list(tickers),
        })
        return plan
    if not missing:
        return plan
    extra = (
        " Also return " + " and ".join(missing)
        + " for the latest annual period. Do not compute a price multiple."
    )
    for task in plan:
        if task.get("agent") == "fundamental":
            task["question"] = str(task.get("question") or "").rstrip() + extra
            for ticker in tickers:
                if ticker not in task["tickers"]:
                    task["tickers"].append(ticker)
            break
    return plan


def _figures(results: dict, concept: str, allowed: set[str]) -> list[tuple[str, str]]:
    chosen: dict[str, tuple[str, str]] = {}
    for row in _rows(results):
        if str(row.get("concept") or "") != concept or row.get("found") is False:
            continue
        ticker = str(row.get("ticker") or "").strip()
        text = _figure_text(row)
        if not ticker or not text or (allowed and ticker not in allowed):
            continue
        period = str(row.get("period_end") or row.get("end") or "")
        current = chosen.get(ticker)
        if current is None or period > current[0]:
            suffix = f" for the period ended {period[:10]}" if period else ""
            chosen[ticker] = (period, f"{text}{suffix}")
    return [(ticker, text) for ticker, (_, text) in chosen.items()]


def _figure_text(row: dict) -> str:
    if row.get("display") not in (None, ""):
        return str(row["display"])
    value = row.get("value")
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _rows(results: dict):
    for result in (results or {}).values():
        if not isinstance(result, dict):
            continue
        for row in result.get("rows") or []:
            if isinstance(row, dict):
                yield row
