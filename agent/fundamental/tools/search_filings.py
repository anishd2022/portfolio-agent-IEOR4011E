"""Search filing prose for companies the caller already named.

A question reads embeddings-sample.parquet once per process: the chunks of
the sampled companies with their vectors. Rows are filtered by CIK, item, and
period before any score, then scored with one matrix multiply against the
query. The query is the only text embedded. A company that is not in the file
returns no passage. A test passes embed, or pytest installs its own encoder;
then that encoder embeds the query and the filtered chunks, so the model is
not loaded. A hit is a quote with a citation, not a reported number.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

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
# 10-K item numbers. Item 1, Item 1A, and Item 7 keep the names already used
# by get_filing_section. A 10-Q is not in this table: its MD&A is Item 2.
_ANNUAL_ITEMS = {
    "1": "business",
    "1A": "risk_factors",
    "1B": "unresolved_staff_comments",
    "1C": "cybersecurity",
    "1D": "executive_officers",
    "2": "properties",
    "3": "legal_proceedings",
    "4": "mine_safety",
    "4A": "executive_officers",
    "5": "market_for_equity",
    "6": "reserved",
    "7": "mda",
    "7A": "market_risk",
    "8": "financial_statements",
    "8A": "supplemental_financial_statements",
    "9": "accountant_changes",
    "9A": "controls_and_procedures",
    "9B": "other_information",
    "9C": "foreign_jurisdiction_inspections",
    "10": "directors_and_governance",
    "11": "executive_compensation",
    "12": "security_ownership",
    "13": "related_transactions",
    "14": "accountant_fees",
    "15": "exhibits",
    "16": "form_summary",
}
# Every section name the chunks carry. An item may also be given by number
# ("1A", "Item 7") or with spaces ("risk factors").
ITEM_NAMES = tuple(dict.fromkeys(_ANNUAL_ITEMS.values()))
_ITEMS.update({name: name for name in ITEM_NAMES})
_ITEMS.update({number.lower(): name for number, name in _ANNUAL_ITEMS.items()})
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
MODEL_NAME = "BAAI/bge-small-en-v1.5"
# The model card asks for this on a retrieval query. Passages stay unprefixed.
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_SAMPLE = "embeddings-sample.parquet"
# (path, mtime) -> chunk rows without vectors, and their unit-length vectors.
_LOADED: dict[tuple, tuple[pd.DataFrame, np.ndarray]] = {}
# Tests assign a function here so a run of pytest does not download the model.
_encoder = None
_model = None


def search_filings(
    tickers: str | tuple[str, ...] | list[str],
    query: str,
    item: str | None = None,
    period: str | None = None,
    as_of: date | str | None = None,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
    limit: int = 5,
    *,
    embed=None,
) -> pd.DataFrame:
    """An item that is not a known section is dropped, and every section is
    searched. frame.attrs["note"] then says so and lists the valid items."""
    item_name = _item(item) if item else None
    frame = _search(tickers, query, item_name, period, as_of, snapshot, universe, limit, embed)
    if item and item_name is None:
        frame.attrs["note"] = (
            f"item {item!r} is not a section name, so every section was searched. "
            f"Valid items: {', '.join(ITEM_NAMES)}."
        )
    return frame


def _search(tickers, query, item_name, period, as_of, snapshot, universe, limit, embed) -> pd.DataFrame:
    names = (tickers,) if isinstance(tickers, str) else tuple(tickers)
    if not names:
        return _empty()
    as_of_text = _as_of(as_of)
    directory = snapshot_dir() if snapshot is None else Path(snapshot)
    universe_frame = load_universe(universe)
    allowed = _allowed(names, period, as_of_text, directory, universe_frame)
    if not str(query).strip() or not allowed:
        return _empty()

    loaded = _load_sample(directory)
    if loaded is None:
        return _empty()
    frame, matrix = loaded
    wanted_period = frame["cik"].map(allowed)
    mask = (
        frame["cik"].isin(list(allowed))
        & (frame["filing_date"] <= as_of_text)
        & (wanted_period.isna() | (frame["period_end"] == wanted_period))
    )
    if item_name is not None:
        mask &= frame["item"] == item_name
    rows = frame[mask]
    if rows.empty:
        return _empty()
    encoder = embed if embed is not None else _encoder
    if encoder is None:
        query_vector = _unit(np.asarray(embed_passages([query], query=True), dtype=np.float32))[0]
        vectors = matrix[mask.to_numpy()]
    else:
        query_vector = _unit(np.asarray(encoder([query], query=True), dtype=np.float32))[0]
        texts = [_embed_input(row) for row in rows.to_dict("records")]
        vectors = _unit(np.asarray(encoder(texts, query=False), dtype=np.float32))
    hits = rows.assign(score=(vectors @ query_vector).astype(np.float64))
    hits = hits[hits["score"] > 0].sort_values(
        ["score", "accession", "text"], ascending=[False, True, True]
    )
    return hits.head(limit).loc[:, list(_COLUMNS)].reset_index(drop=True)


def _load_sample(directory: Path) -> tuple[pd.DataFrame, np.ndarray] | None:
    path = Path(directory) / _SAMPLE
    if not path.is_file():
        return None
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _LOADED:
        frame = pd.read_parquet(path)
        matrix = _unit(np.stack(frame["vector"].to_numpy()).astype(np.float32))
        _LOADED[key] = (frame.drop(columns=["vector"]).reset_index(drop=True), matrix)
    return _LOADED[key]


def _unit(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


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


def embed_passages(texts, *, query: bool = False) -> list[list[float]]:
    prepared = [f"{_QUERY_PREFIX}{text}" for text in texts] if query else list(texts)
    encoded = _load_model().embed(prepared)
    return [vector.tolist() for vector in encoded]


def _load_model():
    global _model
    if _model is None:
        from fastembed import TextEmbedding

        _model = TextEmbedding(MODEL_NAME)
    return _model


def _embed_input(chunk: dict) -> str:
    name = chunk["name"].strip()
    if not name:
        return chunk["text"]
    return f"{name}\n{chunk['text']}"


def _item(item: str) -> str | None:
    key = item.strip().lower()
    key = re.sub(r"^item\s+", "", key).rstrip(".")
    for candidate in (key, re.sub(r"[\s\-]+", "_", key)):
        if candidate in _ITEMS:
            return _ITEMS[candidate]
    return None


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=list(_COLUMNS))
