"""Run the next agent when a calculation is still missing and its input is already in hand.

Agents in one round cannot see each other. A later round used to start only when a
subagent reported a gap. That fails when the coordinator rewrites the question into a
self-contained piece ("what is diluted EPS?") and the specialist answers that piece:
nothing is missing from its task, so the validator passes, and the calculation that
needed the figure never runs.

The dependencies this system can actually chain are the Quant multiples that take a
filing figure Fundamental returns: P/E from diluted EPS, market cap from diluted
shares, and P/B or dividend yield when that per-share figure is already in a row.
This module does not fetch data and does not compute the multiple. It only decides
whether another agent still owes the calculation, and writes that agent's task with
the figure pasted in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# concept Fundamental can return today. P/B and dividend yield have no such line;
# they chain only when some row already carries the per-share figure.
_FETCHABLE = frozenset({"eps_diluted", "shares_diluted"})


@dataclass(frozen=True)
class _Multiple:
    key: str
    concept: str
    spoken: str
    figure: str


def _pe(question: str) -> bool:
    if re.search(
        r"\bp\s*/\s*e\b|price[\s-]*to[\s-]*earnings|price[\s/]+earnings|\bpe\s+ratio\b|earnings\s+multiple",
        question,
        re.I,
    ):
        return True
    has_eps = re.search(r"\beps\b|earnings per share", question, re.I)
    has_price = re.search(r"share price|stock price|current price|latest price", question, re.I)
    combines = re.search(r"\bdivide\b|\bmultiple\b|price[\s-]*to[\s-]*earnings", question, re.I)
    return bool(has_eps and has_price and combines)


def _pb(question: str) -> bool:
    return bool(re.search(r"\bp\s*/\s*b\b|price[\s-]*to[\s-]*book|\bpb\s+ratio\b", question, re.I))


def _yield(question: str) -> bool:
    return bool(re.search(r"dividend\s+yield", question, re.I))


def _cap(question: str) -> bool:
    return bool(re.search(r"market\s+cap(?:itali[sz]ation)?\b", question, re.I))


_MULTIPLES = (
    _Multiple("pe", "eps_diluted", "P/E", "diluted EPS"),
    _Multiple("pb", "book_value_per_share", "P/B", "book value per share"),
    _Multiple("dividend_yield", "dividends_per_share", "dividend yield", "dividends per share"),
    _Multiple("market_cap", "shares_diluted", "market cap", "diluted shares outstanding"),
)
_ASKED = {
    "pe": _pe,
    "pb": _pb,
    "dividend_yield": _yield,
    "market_cap": _cap,
}


def next_tasks(question: str, results: dict, plan: list | None = None) -> list[dict]:
    """Tasks for a later round. Empty when this question needs no chained calculation.

    A multiple whose filing figure is already in some row becomes one Quant task,
    with every figure pasted in. A figure Fundamental can fetch, and has not
    returned, becomes one Fundamental task. Both can be in the same round: Quant
    reads the figures from its question, not from Fundamental's next reply.
    """
    wanted = [item for item in _MULTIPLES if _ASKED[item.key](question or "")]
    if not wanted:
        return []

    ready = [item for item in wanted if not _already_computed(results, item.key) and _figures(results, item.concept)]
    missing = [
        item for item in wanted
        if item.concept in _FETCHABLE and not _figures(results, item.concept) and _can_ask_fundamental(results)
    ]
    tasks = []
    if ready:
        tasks.append(_quant_task(ready, results))
    if missing:
        fundamental = _fundamental_task(missing, results, plan or [])
        if fundamental:
            tasks.append(fundamental)
    return tasks


def _quant_task(ready: list[_Multiple], results: dict) -> dict:
    lines = []
    tickers: list[str] = []
    for item in ready:
        for ticker, text in _figures(results, item.concept):
            if ticker not in tickers:
                tickers.append(ticker)
            lines.append(f"{ticker} {item.figure} is {text}")
    names = " and ".join(item.spoken for item in ready)
    each = " for each ticker" if len(tickers) > 1 else ""
    question = (
        f"{'. '.join(lines)}. Compute the {names}{each} from that figure and the latest price. "
        "Do not look up the filing figure."
    )
    shown = "; ".join(lines)
    return {
        "agent": "quant",
        "question": question,
        "tickers": tickers,
        "feedback": (
            f"price: {shown}; compute the {names} from the latest price and do not look up the filing figure "
            "(asked for by fundamental)"
        ),
    }


def _fundamental_task(missing: list[_Multiple], results: dict, plan: list) -> dict | None:
    tickers = _fundamental_tickers(results, plan)
    if not tickers:
        return None
    figures = " and ".join(item.figure for item in missing)
    names = ", ".join(ticker for ticker in tickers)
    question = (
        f"What is {names} {figures} for the latest annual period? "
        "Return the filing figure only. Do not compute a price multiple."
    )
    return {
        "agent": "fundamental",
        "question": question,
        "tickers": tickers,
        "feedback": (
            f"recheck fundamental: the question needs {figures} from the filings before the price multiple "
            "can be computed; return that figure and do not compute the multiple"
        ),
    }


def _already_computed(results: dict, key: str) -> bool:
    for row in _rows(results, "quant"):
        name = str(row.get("metric") or row.get("concept") or "")
        normalized = name.strip().lower().replace("/", "").replace(" ", "_").replace("p_e", "pe").replace("p_b", "pb")
        if normalized == key and row.get("value") is not None:
            return True
    return False


def _figures(results: dict, concept: str) -> list[tuple[str, str]]:
    """One pasted figure per ticker. The latest period wins when several rows match."""
    chosen: dict[str, tuple[str, str]] = {}
    for row in _rows(results):
        if str(row.get("concept") or "") != concept or row.get("found") is False:
            continue
        ticker = str(row.get("ticker") or "").strip()
        text = _figure_text(row)
        if not ticker or not text:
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


def _can_ask_fundamental(results: dict) -> bool:
    """Ask again only after Fundamental has already run and not crashed.

    The first round is the coordinator's. Opening a Fundamental task before it has
    run would pull a filing agent into questions that were routed elsewhere.
    """
    result = _as_dict(results.get("fundamental"))
    if not result:
        return False
    return not any(
        isinstance(gap, dict) and gap.get("kind") == "agent_error" for gap in (result.get("gaps") or [])
    )


def _fundamental_tickers(results: dict, plan: list) -> list[str]:
    tickers: list[str] = []
    for task in plan:
        if isinstance(task, dict) and task.get("agent") == "fundamental":
            for ticker in task.get("tickers") or []:
                text = str(ticker).strip()
                if text and text not in tickers:
                    tickers.append(text)
    if tickers:
        return tickers
    for row in _rows(results, "fundamental"):
        text = str(row.get("ticker") or "").strip()
        if text and text not in tickers:
            tickers.append(text)
    return tickers


def _rows(results: dict, agent: str | None = None):
    for name, result in (results or {}).items():
        if agent is not None and name != agent:
            continue
        view = _as_dict(result)
        for row in view.get("rows") or []:
            if isinstance(row, dict):
                yield row


def _as_dict(result) -> dict:
    if result is None:
        return {}
    if isinstance(result, dict):
        return result
    rows = getattr(result, "rows", None)
    gaps = getattr(result, "gaps", None)
    if rows is None and gaps is None:
        return {}
    return {
        "rows": [dict(row) for row in rows or ()],
        "gaps": [{"kind": gap.kind, "name": gap.name} for gap in gaps or ()],
    }
