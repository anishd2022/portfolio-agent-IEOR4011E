"""Search stays inside the companies the caller named."""

from pathlib import Path

import pandas as pd

from agent.fundamental.sections import write_section
from agent.fundamental.tools.search_filings import search_filings


def test_search_for_one_company_does_not_return_the_other(tmp_path: Path):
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

    hits = search_filings(
        "ONE",
        "widgets",
        as_of="2026-11-10",
        snapshot=snapshot,
        universe=universe,
    )
    assert list(hits["ticker"]) == ["ONE"]
    assert list(hits["accession"]) == ["0000000001-25-000001"]
    assert "widgets" in hits.iloc[0]["text"]
    assert "0000000002-25-000001" not in set(hits["accession"])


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
