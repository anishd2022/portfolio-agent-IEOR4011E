"""Turn a user question into ticker symbols before the coordinator model runs.

Company names and S&P symbols come from ask_fundamental.tickers_for. Quant
symbols that are not companies, such as SPY and Gold, are matched exactly,
including case. Plain asset words ("oil", "gold", "the S&P 500") come from
data/aliases.csv, in any case: the ETF by default, the front-month future when the
phrase says futures. An alias with no symbol (bitcoin) is reported as not covered.
A name none of these lists contain is reported as unresolved. The model is not
allowed to invent a ticker for it.

Order matters, so a word is read once:
1. multi-word aliases ("brent crude", "gold futures", "heating oil"), longest first;
2. typed Quant symbols, exact case (Gold, WTI, EURUSD) in what is left;
3. single-word aliases (oil, gold, euro) in what is left.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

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
    # Risk terms and question words that are capitalized or mixed case ("VaR")
    "var", "cvar", "etf", "etfs", "ytd", "mtd", "qtd", "cagr", "cpi", "gdp", "eps",
    "beta", "betas", "sortino", "drawdown", "volatility", "correlation",
    "correlations", "monte carlo", "monte", "carlo", "value at risk", "expected shortfall", "bp", "bps",
    "compare", "show", "explain", "plot", "list", "calculate", "compute", "estimate",
    "find", "assume", "suppose", "please", "and", "or", "vs", "versus", "over",
    "during", "since", "between", "from", "in", "on", "for", "of", "with", "my",
    "our", "your", "i", "we", "today", "now", "also", "then", "and the",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}

_ALIASES_CSV = Path(__file__).resolve().parents[2] / "data" / "aliases.csv"

# A mixed-case word such as VaR or CVaR is one token (it used to split into "Va").
_TOKEN = r"[A-Z][A-Za-z]*[a-z][A-Z][A-Za-z]*|(?:[A-Z]\.)+\s*[A-Z][a-z]+|[A-Z][a-z]+(?:-[A-Z][a-z]+)*|[A-Z]{2,}[a-z]*"
# The alternatives are grouped so a multi-word name ("Monte Carlo", "Bank of") joins into one
# phrase whichever alternative each word matched.
_PHRASE = re.compile(rf"\b(?:{_TOKEN})(?:'s)?(?:\s+(?:{_TOKEN})(?:'s)?)*")


@dataclass(frozen=True)
class Resolution:
    pairs: tuple[tuple[str, str], ...]  # (surface in the question, symbol)
    unresolved: tuple[str, ...]
    unsupported: tuple[str, ...] = ()  # an alias with no symbol, such as bitcoin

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


@lru_cache(maxsize=1)
def asset_aliases() -> tuple[tuple[str, str, re.Pattern], ...]:
    """(phrase, symbol, pattern) from data/aliases.csv, more words first, then longer."""
    frame = pd.read_csv(_ALIASES_CSV, comment="#", dtype=str, keep_default_na=False)
    rows = []
    for phrase, symbol in zip(frame["phrase"], frame["symbol"]):
        words = re.findall(r"[a-z0-9]+", phrase.strip().lower())
        if not words:
            continue
        pattern = re.compile(
            r"(?<![A-Za-z0-9])" + r"[^A-Za-z0-9]{1,3}".join(map(re.escape, words)) + r"(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
        rows.append((" ".join(words), symbol.strip(), pattern))
    rows.sort(key=lambda row: (len(row[0].split()), len(row[0])), reverse=True)
    return tuple(rows)


def _aliases(question: str, symbols: set[str], words: int):
    """Match aliases with exactly `words` words (2 means two or more). Blank out what matched."""
    hits: list[tuple[int, str, str]] = []
    unsupported: list[tuple[int, str]] = []
    text = question
    for phrase, symbol, pattern in asset_aliases():
        size = len(phrase.split())
        if (words == 1) != (size == 1):
            continue
        for match in list(pattern.finditer(text)):
            surface = match.group(0)
            if symbol and symbol in symbols:
                hits.append((match.start(), surface, symbol))
            elif not symbol:
                unsupported.append((match.start(), phrase))
            text = text[: match.start()] + " " * len(surface) + text[match.end():]
    return text, hits, unsupported


def _resolved_name_words(tickers: list[str]) -> set[str]:
    if not tickers:
        return set()
    from ask_fundamental import _load_names

    _, names = _load_names()
    wanted = set(tickers)
    return {word for name, ticker in names.items() if ticker in wanted for word in name.split()}


def _blank(text: str, symbols: list[str]) -> str:
    for symbol in symbols:
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", lambda m: " " * len(m.group(0)), text)
    return text


def resolve(question: str) -> Resolution:
    symbols = quant_symbols()
    # 1. multi-word aliases, 2. typed symbols in what is left, 3. single-word aliases.
    rest, multi, unsupported = _aliases(question, symbols, 2)
    typed = _exact(rest, symbols)
    rest, single, unsupported_single = _aliases(_blank(rest, typed), symbols, 1)
    alias_hits = sorted(multi + single)
    unsupported = sorted(unsupported + unsupported_single)
    covered = {word.lower() for _, surface, _ in alias_hits for word in re.findall(r"[A-Za-z0-9]+", surface)}
    covered |= {word for _, phrase in unsupported for word in phrase.split()}
    covered |= {symbol.lower() for symbol in typed}

    ordered: list[str] = []
    for symbol in list(tickers_for(question)) + typed + [symbol for _, _, symbol in alias_hits]:
        if symbol not in ordered:
            ordered.append(symbol)

    surfaces: dict[str, str] = {surface_symbol: surface for _, surface, surface_symbol in reversed(alias_hits)}
    unresolved: list[str] = []
    for phrase in _phrases(question):
        if phrase.lower() in _SKIP:
            continue
        words = {word.lower() for word in re.findall(r"[A-Za-z0-9]+", phrase)}
        # A phrase made only of skip words ("Monte Carlo VaR"), alias words, or the words
        # of a company already resolved ("Bank" and "America" once BAC is found) is not a miss.
        if words <= (covered | _SKIP | _resolved_name_words(ordered)):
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
    return Resolution(
        pairs,
        tuple(dict.fromkeys(unresolved)),
        tuple(dict.fromkeys(phrase for _, phrase in unsupported)),
    )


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
