"""Search filing prose for companies the caller already named.

Chunks come from the section Markdown. The CIK filter runs before any
similarity score. Each chunk is a local term-frequency vector, and the score
is cosine similarity with the query. There is no hosted model and no call to
EDGAR. A hit is a quote with a citation, not a reported number.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pandas as pd

from agent.fundamental.sections import read_section
from agent.fundamental.store.snapshot import read_filings, snapshot_dir
from agent.fundamental.tools.get_financials import _as_of, _resolve_period
from agent.universe import load_universe, lookup_ticker

_ITEMS = {
    "business": "business",
    "risk factors": "risk_factors",
    "risk_factors": "risk_factors",
    "mda": "mda",
    "md&a": "mda",
}
_COLUMNS = (
    "ticker",
    "cik",
    "name",
    "form",
    "filing_date",
    "period_end",
    "accession",
    "item",
    "text",
    "score",
)
_WORDS = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    """
    a an the of and or to for in on at by from with about what does do is are was
    were be been say says said mention mentions discuss discusses how why which
    who this that these those it its their company companies filing filings form
    """.split()
)
_CHUNK_WORDS = 180
_CACHE: dict[tuple, list[dict]] = {}


def search_filings(
    tickers: str | tuple[str, ...] | list[str],
    query: str,
    item: str | None = None,
    period: str | None = None,
    as_of: date | str | None = None,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
    limit: int = 5,
) -> pd.DataFrame:
    names = (tickers,) if isinstance(tickers, str) else tuple(tickers)
    if not names:
        return _empty()
    item_name = _item(item) if item else None
    as_of_text = _as_of(as_of)
    directory = snapshot_dir() if snapshot is None else Path(snapshot)
    universe_frame = load_universe(universe)
    allowed = _allowed(names, period, as_of_text, directory, universe_frame)
    query_counts = Counter(_tokens(query))
    if not query_counts or not allowed:
        return _empty()

    scored = []
    for chunk in _chunks(directory, set(allowed), universe_frame):
        period_end = allowed.get(chunk["cik"])
        if period_end is not None and chunk["period_end"] != period_end:
            continue
        if item_name is not None and chunk["item"] != item_name:
            continue
        if chunk["filing_date"] > as_of_text:
            continue
        score = _cosine(query_counts, Counter(_tokens(f"{chunk['name']} {chunk['text']}")))
        if score <= 0:
            continue
        scored.append({**chunk, "score": score})
    scored.sort(key=lambda row: (-row["score"], row["accession"], row["text"]))
    return pd.DataFrame(scored[:limit], columns=list(_COLUMNS))


def _allowed(tickers, period, as_of, directory, universe) -> dict[str, str | None]:
    allowed: dict[str, str | None] = {}
    filings = read_filings(directory) if period else None
    for ticker in tickers:
        company = lookup_ticker(universe, ticker)
        if period is None:
            allowed[company["cik"]] = None
            continue
        resolved = _resolve_period(filings, company["cik"], period, as_of)
        if resolved is not None:
            allowed[company["cik"]] = resolved[0]
    return allowed


def _chunks(directory: Path, ciks: set[str], universe: pd.DataFrame) -> list[dict]:
    names = {}
    for _, row in universe.drop_duplicates("cik").iterrows():
        names[row["cik"]] = row["name"]
    chunks = []
    for cik in sorted(ciks):
        chunks.extend(_company_chunks(directory, cik, names.get(cik, "")))
    return chunks


def _company_chunks(directory: Path, cik: str, name: str) -> list[dict]:
    root = directory / "sections" / cik
    if not root.is_dir():
        return []
    files = sorted(root.glob("*/*.md"))
    stamp = tuple((str(path), path.stat().st_mtime_ns) for path in files)
    key = (str(directory), cik, stamp)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    rows = []
    for path in files:
        fields, body = read_section(path)
        rows.extend(_chunk_section(fields, body, name))
    _CACHE[key] = rows
    return rows


def _chunk_section(fields: dict[str, str], body: str, name: str) -> list[dict]:
    heading = fields.get("item", "")
    blocks: list[tuple[str, list[str]]] = []
    words: list[str] = []
    for line in body.splitlines():
        text = line.strip()
        if not text:
            continue
        if _heading(text):
            if words:
                blocks.append((heading, words))
                words = []
            heading = text
            continue
        words.extend(text.split())
    if words:
        blocks.append((heading, words))

    rows = []
    for block_heading, block_words in blocks:
        for start in range(0, len(block_words), _CHUNK_WORDS):
            window = block_words[start : start + _CHUNK_WORDS]
            quote = block_heading + "\n" + " ".join(window)
            rows.append(
                {
                    "ticker": fields.get("ticker", ""),
                    "cik": fields.get("cik", ""),
                    "name": name,
                    "form": fields.get("form", ""),
                    "filing_date": fields.get("filing_date", ""),
                    "period_end": fields.get("period_of_report", ""),
                    "accession": fields.get("accession", ""),
                    "item": fields.get("item", ""),
                    "text": quote.strip(),
                }
            )
            if start + _CHUNK_WORDS >= len(block_words):
                break
    return rows


def _heading(line: str) -> bool:
    if len(line) > 90 or len(line.split()) > 12:
        return False
    return line[-1] not in ".!?;:"


def _tokens(text: str) -> list[str]:
    return [
        token
        for token in _WORDS.findall(text.lower())
        if len(token) >= 3 and token not in _STOP and not token.isdigit()
    ]


def _cosine(query: Counter, document: Counter) -> float:
    dot = sum(query[token] * document[token] for token in query)
    if dot <= 0:
        return 0.0
    query_norm = math.sqrt(sum(count * count for count in query.values()))
    if query_norm == 0:
        return 0.0
    return dot / query_norm


def _item(item: str) -> str:
    name = _ITEMS.get(item.strip().lower())
    if name is None:
        raise ValueError(f"unknown item: {item}")
    return name


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=list(_COLUMNS))
