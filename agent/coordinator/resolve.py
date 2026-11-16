"""Turn a user question into ticker symbols before the coordinator model runs.

Company names and S&P symbols come from ask_fundamental.tickers_for. Quant
symbols that are not companies, such as SPY and Gold, are matched exactly,
including case. A name the lists do not contain is reported as unresolved.
The model is not allowed to invent a ticker for it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ask_fundamental import tickers_for

# Words that show up capitalized in a finance question and are not companies.
# "Exxon" is not in this set, so a missed name stays unresolved. "Treasury"
# and "China" are, so a yield question or a filing topic is not treated as a
# company the resolver failed to find.
_SKIP = {
    "what", "how", "is", "if", "when", "why", "where", "who", "give", "tell",
    "which", "can", "does", "did", "will", "should", "could", "the", "this",
    "next", "month", "last", "year", "treasury", "china", "revenue", "risk",
    "factors", "curve", "rates", "rate", "inflation", "unemployment",
    "portfolio", "sharpe", "return", "price", "yield", "federal", "funds",
    "real", "latest", "annual", "quarter", "period", "window", "position",
    "stock", "stocks", "company", "filing", "market", "markets", "economy",
    "growth", "level", "change", "percent", "percentage", "points",
}

_TOKEN = r"(?:[A-Z]\.)+\s*[A-Z][a-z]+|[A-Z][a-z]+(?:-[A-Z][a-z]+)*|[A-Z]{2,}[a-z]*"
_PHRASE = re.compile(rf"\b{_TOKEN}(?:'s)?(?:\s+{_TOKEN}(?:'s)?)*")


@dataclass(frozen=True)
class Resolution:
    pairs: tuple[tuple[str, str], ...]  # (surface in the question, symbol)
    unresolved: tuple[str, ...]

    @property
    def symbols(self) -> set[str]:
        return {symbol for _, symbol in self.pairs}


def soft_names(question: str) -> tuple[tuple[str, str], ...]:
    """Company names in any case. For an earlier turn in a thread, not the current question.

    The current question still goes through resolve(), which keeps the
    capitalization rule. A follow-up can use a lowercase name from earlier.
    """
    from ask_fundamental import _load_names, _norm

    _, names = _load_names()
    text = _norm(question)
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name, ticker in sorted(names.items(), key=lambda item: len(item[0]), reverse=True):
        if len(name) < 4 or ticker in seen:
            continue
        if f" {name} " in text:
            seen.add(ticker)
            found.append((name, ticker))
    return tuple(found)


def quant_symbols() -> set[str]:
    """Tickers Quant can price. Case is part of the name: Gold is not GLD."""
    from agent.quant.instruments import UNIVERSE_A
    from agent.quant.universe_v2 import UNIVERSE_V2

    symbols = {item.ticker for item in UNIVERSE_A}
    symbols.update(asset.ticker for asset in UNIVERSE_V2 if asset.owner == "quant")
    return symbols


def resolve(question: str) -> Resolution:
    symbols = quant_symbols()
    ordered: list[str] = []
    for symbol in list(tickers_for(question)) + _exact(question, symbols):
        if symbol not in ordered:
            ordered.append(symbol)

    surfaces: dict[str, str] = {}
    unresolved: list[str] = []
    for phrase in _phrases(question):
        if phrase.lower() in _SKIP:
            continue
        matched = list(tickers_for(phrase))
        if not matched and phrase in symbols:
            matched = [phrase]
        if matched:
            for symbol in matched:
                surfaces.setdefault(symbol, phrase)
            continue
        if _unresolved_name(phrase):
            unresolved.append(phrase)

    pairs = tuple((surfaces.get(symbol, symbol), symbol) for symbol in ordered)
    return Resolution(pairs, tuple(dict.fromkeys(unresolved)))


def _exact(question: str, symbols: set[str]) -> list[str]:
    found = []
    for symbol in symbols:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", question):
            found.append(symbol)
    found.sort(key=question.find)
    return found


def _phrases(question: str) -> list[str]:
    raw = [re.sub(r"'s$", "", match.group(0)) for match in _PHRASE.finditer(question)]
    raw.sort(key=len, reverse=True)
    kept: list[str] = []
    for phrase in raw:
        if any(phrase != longer and phrase in longer for longer in kept):
            continue
        kept.append(phrase)
    kept.sort(key=lambda phrase: question.find(phrase))
    return kept


def _unresolved_name(phrase: str) -> bool:
    """A missed company name. A series mnemonic such as CPI is all caps, so it is not one."""
    if phrase.lower() in _SKIP:
        return False
    if "." in phrase or " " in phrase:
        return True
    return any(character.islower() for character in phrase)
