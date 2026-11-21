"""The request and the result shared by every subagent.

The coordinator passes a request. handle() returns a result.
A citation locates a filing. A gap names something this agent does not own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Request:
    question: str
    tickers: tuple[str, ...] = ()
    as_of: date | str | None = None

    def __post_init__(self) -> None:
        tickers = (self.tickers,) if isinstance(self.tickers, str) else tuple(self.tickers)
        object.__setattr__(self, "tickers", tickers)


@dataclass(frozen=True)
class Citation:
    source: str
    ticker: str
    date: str
    id: str
    form: str = ""
    period_end: str = ""
    concept: str = ""
    label: str = ""  # short reference for the user's answer, e.g. "MSFT 10-K FY26"; optional


@dataclass(frozen=True)
class Gap:
    kind: str
    name: str


@dataclass(frozen=True)
class Result:
    text: str
    rows: tuple[dict, ...]
    passages: tuple[dict, ...]
    citations: tuple[Citation, ...]
    gaps: tuple[Gap, ...]
