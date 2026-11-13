"""Search stays inside the companies the caller named.

The vectors in these tests are supplied by the test. Pytest does not load
BAAI/bge-small-en-v1.5.
"""

from pathlib import Path

import pandas as pd

from agent.fundamental.sections import write_section
from agent.fundamental.tools.search_filings import _company_chunks, _company_vectors, search_filings


def test_search_for_one_company_does_not_return_the_other(tmp_path: Path, monkeypatch):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "risk_factors",
        "Alpha supplies widgets to its own customers.",
    )
    _section(
        snapshot,
        "0000000002",
        "TWO",
        "0000000002-25-000001",
        "risk_factors",
        "Beta also supplies widgets and buys parts from Alpha.",
    )
    seen: list[str] = []

    def embed(texts, *, query=False):
        seen.extend(texts)
        return [[1.0, 0.0] if "widget" in text.lower() else [0.0, 1.0] for text in texts]

    def _model(*args, **kwargs):
        raise AssertionError("the embedding model was loaded")

    monkeypatch.setattr("agent.fundamental.tools.search_filings.embed_passages", _model)
    hits = search_filings(
        "ONE",
        "widgets",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
        embed=embed,
    )
    assert list(hits["ticker"]) == ["ONE"]
    assert list(hits["accession"]) == ["0000000001-25-000001"]
    assert "widgets" in hits.iloc[0]["text"]
    assert "0000000002-25-000001" not in set(hits["accession"])
    assert all("Beta" not in text for text in seen)


def test_item_filter_drops_the_other_section(tmp_path: Path):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "business",
        "The company designs phones.",
    )
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "risk_factors",
        "Tariffs on imports are a supply risk.",
    )

    business = search_filings(
        "ONE",
        "tariffs",
        item="business",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    risks = search_filings(
        "ONE",
        "tariffs",
        item="risk factors",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    assert business.empty
    assert list(risks["item"]) == ["risk_factors"]
    assert "Tariffs" in risks.iloc[0]["text"]


def test_vectors_for_one_company_are_written_once(tmp_path: Path):
    calls = []

    def embed(texts, *, query=False):
        calls.append(list(texts))
        return [[1.0, 0.0] for _ in texts]

    first_company = [_piece("0000000001", "Alpha", "0000000001-25-000001", "Alpha supplies widgets.")]
    second_company = [_piece("0000000002", "Beta", "0000000002-25-000001", "Beta buys parts.")]
    first = _company_vectors(tmp_path, "0000000001", first_company, "stamp-a", embed, True)
    again = _company_vectors(tmp_path, "0000000001", first_company, "stamp-a", embed, True)
    _company_vectors(tmp_path, "0000000002", second_company, "stamp-b", embed, True)
    _company_vectors(tmp_path, "0000000001", first_company, "stamp-c", embed, True)
    table = pd.read_parquet(tmp_path / "vectors.parquet")
    assert first == again
    assert len(calls) == 3
    assert set(table["cik"]) == {"0000000001", "0000000002"}
    assert list(table.loc[table["cik"] == "0000000001", "source_stamp"]) == ["stamp-c"]


def test_any_10k_section_name_or_number_filters_and_an_unknown_item_is_dropped(tmp_path: Path):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "document",
        "\n".join(
            [
                "Item 1A. Risk Factors",
                "Tariffs on imports are a supply risk.",
                "Item 3. Legal Proceedings",
                "The company is a defendant in a supply contract case.",
            ]
        ),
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


def test_search_chunks_the_whole_document(tmp_path: Path):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "risk_factors",
        "Only the named risk file mentions zirconium alloys.",
    )
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "document",
        "\n".join(
            [
                "Item 1A. Risk Factors",
                "Tariffs on imports are a supply risk.",
                "Item 3. Legal Proceedings",
                "The company is a defendant in a supply contract case.",
            ]
        ),
    )

    legal = search_filings(
        "ONE",
        "defendant contract",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    risks = search_filings(
        "ONE",
        "tariffs",
        item="risk factors",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    named_only = search_filings(
        "ONE",
        "zirconium alloys",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    assert list(legal["item"]) == ["legal_proceedings"]
    assert "defendant" in legal.iloc[0]["text"]
    assert list(risks["item"]) == ["risk_factors"]
    assert "Tariffs" in risks.iloc[0]["text"]
    assert named_only.empty


def test_question_path_reads_the_sample_and_skips_a_missing_company(tmp_path: Path, monkeypatch):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    _section(
        snapshot,
        "0000000001",
        "ONE",
        "0000000001-25-000001",
        "risk_factors",
        "Alpha supplies widgets to its own customers.",
    )
    _section(
        snapshot,
        "0000000002",
        "TWO",
        "0000000002-25-000001",
        "risk_factors",
        "Beta also supplies widgets and buys parts from Alpha.",
    )
    chunks = _company_chunks(snapshot, "0000000001", "Alpha")
    pd.DataFrame([{**chunk, "vector": [1.0, 0.0], "model": "test"} for chunk in chunks]).to_parquet(
        snapshot / "embeddings-sample.parquet", index=False
    )
    calls = []

    def embed(texts, *, query=False):
        calls.append(query)
        assert query
        return [[1.0, 0.0]]

    monkeypatch.setattr("agent.fundamental.tools.search_filings._encoder", None)
    monkeypatch.setattr("agent.fundamental.tools.search_filings.embed_passages", embed)
    hits = search_filings(
        "ONE",
        "widgets",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    missing = search_filings(
        "TWO",
        "widgets",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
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


def _universe(path: Path) -> None:
    pd.DataFrame(
        [
            {
                "ticker": "ONE",
                "name": "Alpha",
                "asset_class": "equity",
                "cik": "0000000001",
                "filing_tag": "10-K",
                "snapshot_date": "2026-11-10",
            },
            {
                "ticker": "TWO",
                "name": "Beta",
                "asset_class": "equity",
                "cik": "0000000002",
                "filing_tag": "10-K",
                "snapshot_date": "2026-11-10",
            },
        ]
    ).astype("string").to_parquet(path, index=False)


def _piece(cik: str, name: str, accession: str, sentence: str) -> dict:
    return {
        "ticker": "ONE" if cik.endswith("1") else "TWO",
        "cik": cik,
        "name": name,
        "form": "10-K",
        "filing_date": "2025-02-15",
        "period_end": "2024-12-31",
        "accession": accession,
        "item": "risk_factors",
        "text": sentence,
    }


def _section(directory: Path, cik: str, ticker: str, accession: str, item: str, sentence: str) -> None:
    write_section(
        directory,
        {
            "cik": cik,
            "ticker": ticker,
            "form": "10-K",
            "filing_date": "2025-02-15",
            "period_of_report": "2024-12-31",
            "fiscal_year": 2024,
            "fiscal_period": "FY",
            "accession": accession,
            "primary_document_url": "https://example.test/filing.htm",
        },
        item,
        sentence,
    )
