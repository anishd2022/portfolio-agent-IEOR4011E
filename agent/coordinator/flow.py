"""Plan a dependent calculation before any agent runs, then fill it once the figure exists.

A price multiple needs a filing figure and a price. Those belong to different agents,
and the agents in one round cannot see each other. The coordinator writes both steps
up front. The first step fetches the filing figure (and anything else that does not
need it). The later step is Quant, and it runs only after that figure is in hand.
The number is pasted into Quant's question here, so the routing model is not called
again and the validator does not open a round just to pass the figure across.

P/B and dividend yield are not planned. The filing tools have no line for book value
per share or dividends per share, so there is nothing to hand to Quant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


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

# A Quant task that also asks for one of these is kept and run with the multiple,
# so a question that wants both a multiple and a return does not lose the return.
_OTHER_QUANT = re.compile(
    r"volatil|sharpe|drawdown|\bvar\b|cvar|\bbeta\b|\breturn\b|correlat|stress|portfolio",
    re.I,
)


def split_flow(question: str, plan: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return the first round, and the Quant step that waits on a filing figure.

    Questions that do not ask for a P/E or a market cap keep the plan they were given
    and an empty flow. Quant is taken out of the first round so it cannot run before
    the figure exists. A Quant question that also asks for a return or a risk number
    is carried onto the second step.
    """
    needed = [item for item in _NEEDS if _ASKED[item.concept](question or "")]
    if not needed:
        return plan, []

    tickers: list[str] = []
    for task in plan:
        if task.get("agent") == "macro":
            continue
        for ticker in task.get("tickers") or []:
            text = str(ticker).strip()
            if text and text not in tickers:
                tickers.append(text)
    if not tickers:
        return plan, []

    now = [dict(task) for task in plan if task.get("agent") != "quant"]
    deferred = [task for task in plan if task.get("agent") == "quant"]
    now = _with_fundamental(now, needed, tickers)
    also = " ".join(
        str(task.get("question") or "").strip()
        for task in deferred
        if _OTHER_QUANT.search(str(task.get("question") or ""))
    ).strip()
    step = {
        "agent": "quant",
        "needs": [
            {"concept": item.concept, "spoken": item.spoken, "figure": item.figure}
            for item in needed
        ],
        "tickers": tickers,
        "also": also,
    }
    return now, [step]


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
    also = str(step.get("also") or "").strip()
    if also:
        question = f"{question} Also answer: {also}"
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
