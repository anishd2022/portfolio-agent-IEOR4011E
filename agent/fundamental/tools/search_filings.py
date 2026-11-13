"""Search filing prose for companies the caller already named.

Chunks come from document.md, the full primary document, when that file
exists. Otherwise they come from the named section files. The CIK filter
runs before any similarity score. A question reads embeddings-sample.parquet
and joins each chunk on chunk_id. It does not embed those chunks. The query
is the only text embedded then.
A company that is not in the file returns no passage. A test passes embed,
or pytest installs its own encoder, so the model is not loaded. A hit is a
quote with a citation, not a reported number.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import numpy as np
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
_VECTORS = "vectors.parquet"
_SAMPLE = "embeddings-sample.parquet"
_MODEL_VERSION = "bge-small-en-v1.5-document"
_ITEM_HEADING = re.compile(r"^Item\s+(\d+[A-Z]?)[.\u2013\u2014\-:]", re.I)
_CHUNK_WORDS = 180
_CACHE: dict[tuple, list[dict]] = {}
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

    chunks = _chunks(directory, set(allowed), universe_frame)
    kept = {id(chunk) for chunk in chunks if _selected(chunk, allowed, item_name, as_of_text)}
    if not kept:
        return _empty()
    if embed is None and _encoder is None:
        vectors = _sample_vectors(directory, chunks)
        if all(vector is None or id(chunk) not in kept for chunk, vector in zip(chunks, vectors)):
            return _empty()
        query_vector = _encode(embed_passages, [query], query=True)[0]
    else:
        encoder, cache = _encoder_for(embed)
        vectors = _vectors(directory, chunks, encoder, cache)
        query_vector = _encode(encoder, [query], query=True)[0]
    scored = []
    for chunk, vector in zip(chunks, vectors):
        if vector is None or id(chunk) not in kept:
            continue
        score = _cosine(query_vector, vector)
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
    files = _source_files(root)
    stamp = tuple((str(path), path.stat().st_mtime_ns) for path in files)
    key = (str(directory), cik, stamp)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    rows = []
    for path in files:
        fields, body = read_section(path)
        rows.extend(_chunk_section(fields, body, name))
    _assign_chunk_ids(rows)
    _CACHE[key] = rows
    return rows


def _source_files(root: Path) -> list[Path]:
    files = []
    for accession in sorted(path for path in root.iterdir() if path.is_dir()):
        document = accession / "document.md"
        if document.is_file():
            files.append(document)
        else:
            files.extend(sorted(accession.glob("*.md")))
    return files


def _chunk_section(fields: dict[str, str], body: str, name: str) -> list[dict]:
    file_item = fields.get("item", "")
    form = fields.get("form", "")
    heading = file_item
    current = file_item
    blocks: list[tuple[str, str, list[str]]] = []
    words: list[str] = []

    def flush() -> None:
        if words:
            blocks.append((heading, current, words.copy()))
            words.clear()

    for line in body.splitlines():
        text = line.strip()
        if not text:
            continue
        named = _named_item(text, form) if file_item == "document" else None
        if named:
            flush()
            heading = text
            current = named
            continue
        if _heading(text):
            flush()
            heading = text
            continue
        words.extend(text.split())
    flush()

    rows = []
    for block_heading, item_name, block_words in blocks:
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
                    "item": item_name,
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


def _selected(chunk: dict, allowed: dict[str, str | None], item_name: str | None, as_of_text: str) -> bool:
    period_end = allowed.get(chunk["cik"])
    if period_end is not None and chunk["period_end"] != period_end:
        return False
    if item_name is not None and chunk["item"] != item_name:
        return False
    return chunk["filing_date"] <= as_of_text


def chunk_id(cik: str, accession: str, index: int) -> str:
    """Identity of one piece inside one filing.

    index is the piece's position in the chunker output for that accession,
    starting at 0. The same cut of the same file always yields the same id.
    """
    return f"{cik}:{accession}:{index}"


def _assign_chunk_ids(rows: list[dict]) -> None:
    counts: dict[str, int] = {}
    for row in rows:
        accession = row["accession"]
        index = counts.get(accession, 0)
        row["chunk_id"] = chunk_id(row["cik"], accession, index)
        counts[accession] = index + 1


def _sample_vectors(directory: Path, chunks: list[dict]) -> list[list[float] | None]:
    path = Path(directory) / _SAMPLE
    if not path.is_file() or not chunks:
        return [None] * len(chunks)
    frame = pd.read_parquet(path, columns=["chunk_id", "vector"])
    stored: dict[str, list[float]] = {}
    for row in frame.itertuples(index=False):
        stored[str(row.chunk_id)] = [float(value) for value in row.vector]
    return [stored.get(chunk.get("chunk_id", "")) for chunk in chunks]


def _encoder_for(embed):
    if embed is not None:
        return embed, False
    if _encoder is not None:
        return _encoder, False
    return embed_passages, True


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


def _vectors(directory: Path, chunks: list[dict], encoder, cache: bool) -> list[list[float]]:
    grouped: dict[str, list[int]] = {}
    for index, chunk in enumerate(chunks):
        grouped.setdefault(chunk["cik"], []).append(index)
    vectors: list[list[float] | None] = [None] * len(chunks)
    for cik, indexes in grouped.items():
        company = [chunks[index] for index in indexes]
        encoded = _company_vectors(directory, cik, company, _stamp(directory, cik), encoder, cache)
        for index, vector in zip(indexes, encoded):
            vectors[index] = vector
    return vectors


def _company_vectors(directory, cik, chunks, stamp, encoder, cache: bool) -> list[list[float]]:
    if not chunks:
        return []
    if not cache:
        return _encode(encoder, [_embed_input(chunk) for chunk in chunks], query=False)
    path = Path(directory) / _VECTORS
    frame = _read_vectors(path)
    if frame.empty:
        saved = frame
    else:
        saved = frame[(frame["cik"] == cik) & (frame["source_stamp"] == stamp) & (frame["model"] == _MODEL_VERSION)]
    if _same_chunks(saved, chunks):
        return [[float(value) for value in vector] for vector in saved["vector"]]
    vectors = _encode(encoder, [_embed_input(chunk) for chunk in chunks], query=False)
    rows = []
    for chunk, vector in zip(chunks, vectors):
        rows.append({**chunk, "vector": vector, "source_stamp": stamp, "model": _MODEL_VERSION})
    fresh = pd.DataFrame(rows)
    kept = fresh if frame.empty else pd.concat([frame[frame["cik"] != cik], fresh], ignore_index=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    kept.to_parquet(path, index=False)
    return vectors


def _same_chunks(saved: pd.DataFrame, chunks: list[dict]) -> bool:
    if len(saved) != len(chunks):
        return False
    for column in ("text", "name", "accession", "item"):
        stored = [str(value) for value in saved[column]]
        current = [str(chunk[column]) for chunk in chunks]
        if stored != current:
            return False
    return True


def _read_vectors(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    frame = pd.read_parquet(path)
    if "cik" not in frame.columns or "model" not in frame.columns:
        return pd.DataFrame()
    return frame


def _stamp(directory: Path, cik: str) -> str:
    root = directory / "sections" / cik
    if not root.is_dir():
        return ""
    return "|".join(
        f"{path.relative_to(root)}:{path.stat().st_mtime_ns}" for path in _source_files(root)
    )


def _named_item(line: str, form: str) -> str | None:
    if len(line) > 180:
        return None
    match = _ITEM_HEADING.match(line)
    if not match:
        return None
    number = match.group(1).upper()
    annual = form.upper().startswith("10-K")
    quarterly = form.upper().startswith("10-Q")
    if number == "1A":
        return "risk_factors"
    if number == "2" and quarterly:
        return "mda"
    if annual and number in _ANNUAL_ITEMS:
        return _ANNUAL_ITEMS[number]
    return f"item_{number.lower()}"


def _embed_input(chunk: dict) -> str:
    name = chunk["name"].strip()
    if not name:
        return chunk["text"]
    return f"{name}\n{chunk['text']}"


def _encode(encoder, texts: list[str], *, query: bool) -> list[list[float]]:
    if not texts:
        return []
    return [[float(value) for value in vector] for vector in encoder(texts, query=query)]


def _cosine(left, right) -> float:
    one = np.asarray(left, dtype=np.float64)
    other = np.asarray(right, dtype=np.float64)
    denom = float(np.linalg.norm(one) * np.linalg.norm(other))
    if denom == 0.0:
        return 0.0
    return float(np.dot(one, other) / denom)


def _item(item: str) -> str | None:
    key = item.strip().lower()
    key = re.sub(r"^item\s+", "", key).rstrip(".")
    for candidate in (key, re.sub(r"[\s\-]+", "_", key)):
        if candidate in _ITEMS:
            return _ITEMS[candidate]
    return None


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=list(_COLUMNS))
