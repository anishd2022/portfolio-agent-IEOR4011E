"""Search stays inside the companies the caller named.

Each test writes a small embeddings-sample.parquet. The vectors are supplied
by the test or by the conftest's encoder. Pytest does not load
BAAI/bge-small-en-v1.5.
"""

from pathlib import Path

import pandas as pd

from agent.fundamental.tools.search_filings import search_filings


def test_search_for_one_company_does_not_return_the_other(tmp_path: Path, monkeypatch):
    universe, snapshot = _setup(
        tmp_path,
        _chunk("ONE", "risk_factors", "Alpha supplies widgets to its own customers."),
        _chunk("TWO", "risk_factors", "Beta also supplies widgets and buys parts from Alpha."),
    )
    seen: list[str] = []

    def embed(texts, *, query=False):
        seen.extend(texts)
        return [[1.0, 0.0] if "widget" in text.lower() else [0.0, 1.0] for text in texts]

    def _model(*args, **kwargs):
        raise AssertionError("the embedding model was loaded")

    monkeypatch.setattr("agent.fundamental.tools.search_filings.embed_passages", _model)
    hits = search_filings(
        "ONE", "widgets", as_of="2026-11-10", snapshot=snapshot, universe=universe, embed=embed
    )
    assert list(hits["ticker"]) == ["ONE"]
    assert list(hits["accession"]) == ["0000000001-25-000001"]
    assert "widgets" in hits.iloc[0]["text"]
    assert all("Beta" not in text for text in seen)


def test_item_filter_drops_the_other_section(tmp_path: Path):
    universe, snapshot = _setup(
        tmp_path,
        _chunk("ONE", "business", "The company designs phones."),
        _chunk("ONE", "risk_factors", "Tariffs on imports are a supply risk."),
    )

    def run(item):
        return search_filings(
            "ONE", "tariffs", item=item, as_of="2026-11-10", snapshot=snapshot, universe=universe
        )

    assert run("business").empty
    risks = run("risk factors")
    assert list(risks["item"]) == ["risk_factors"]
    assert "Tariffs" in risks.iloc[0]["text"]


def test_any_10k_section_name_or_number_filters_and_an_unknown_item_is_dropped(tmp_path: Path):
    universe, snapshot = _setup(
        tmp_path,
        _chunk("ONE", "risk_factors", "Item 1A. Risk Factors\nTariffs on imports are a supply risk."),
        _chunk("ONE", "legal_proceedings", "Item 3. Legal Proceedings\nThe company is a defendant in a supply contract case."),
    )

    def run(item):
        return search_filings(
            "ONE", "supply", item=item, as_of="2026-11-10", snapshot=snapshot, universe=universe
        )

    for item in ("legal_proceedings", "Legal Proceedings", "Item 3", "3"):
        legal = run(item)
        assert list(legal["item"]) == ["legal_proceedings"], item
        assert "note" not in legal.attrs
    unknown = run("Consolidated Statements of Operations")
    assert set(unknown["item"]) == {"legal_proceedings", "risk_factors"}
    assert "every section was searched" in unknown.attrs["note"]
    assert "legal_proceedings" in unknown.attrs["note"]


def test_question_path_reads_stored_vectors_and_skips_a_missing_company(tmp_path: Path, monkeypatch):
    universe, snapshot = _setup(
        tmp_path,
        _chunk("ONE", "risk_factors", "Alpha supplies widgets to its own customers."),
    )
    calls = []

    def embed(texts, *, query=False):
        calls.append(query)
        assert query
        return [[1.0, 0.0]]

    monkeypatch.setattr("agent.fundamental.tools.search_filings._encoder", None)
    monkeypatch.setattr("agent.fundamental.tools.search_filings.embed_passages", embed)
    hits = search_filings("ONE", "widgets", as_of="2026-11-10", snapshot=snapshot, universe=universe)
    missing = search_filings("TWO", "widgets", as_of="2026-11-10", snapshot=snapshot, universe=universe)
    assert list(hits["ticker"]) == ["ONE"]
    assert missing.empty
    assert calls == [True]


def test_apple_china_search_stays_inside_apple():
    hits = search_filings("AAPL", "China mainland", as_of="2026-11-10")
    assert not hits.empty
    assert set(hits["ticker"]) == {"AAPL"}
    assert set(hits["accession"]) == {"0000320193-26-000026"}
    assert "China" in " ".join(hits["text"])
    assert "0000018230-26-000008" not in set(hits["accession"])


_COMPANIES = {"ONE": ("0000000001", "Alpha"), "TWO": ("0000000002", "Beta")}


def _chunk(ticker: str, item: str, text: str) -> dict:
    cik, name = _COMPANIES[ticker]
    return {
        "ticker": ticker,
        "cik": cik,
        "name": name,
        "form": "10-K",
        "filing_date": "2025-02-15",
        "period_end": "2024-12-31",
        "accession": f"{cik}-25-000001",
        "item": item,
        "text": text,
    }


def _setup(tmp_path: Path, *chunks: dict) -> tuple[Path, Path]:
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    pd.DataFrame(
        [
            {
                "ticker": ticker,
                "name": name,
                "asset_class": "equity",
                "cik": cik,
                "filing_tag": "10-K",
                "snapshot_date": "2026-11-10",
            }
            for ticker, (cik, name) in _COMPANIES.items()
        ]
    ).astype("string").to_parquet(universe, index=False)
    rows = [
        {"chunk_id": f"{chunk['cik']}:{chunk['accession']}:{index}", **chunk, "vector": [1.0, 0.0], "model": "test"}
        for index, chunk in enumerate(chunks)
    ]
    pd.DataFrame(rows).to_parquet(snapshot / "embeddings-sample.parquet", index=False)
    return universe, snapshot
