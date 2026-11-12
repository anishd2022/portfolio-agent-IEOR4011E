"""document.md is what get_filing_section reads. The HTML stays in ingest."""

from pathlib import Path

import pandas as pd
import pytest

from agent.fundamental.ingest.sections import document_text, sections_from_html
from agent.fundamental.schema import FACT_COLUMNS
from agent.fundamental.sections import write_section
from agent.fundamental.store.snapshot import write_snapshot
from agent.fundamental.tools.get_filing_section import get_filing_section

SENTENCE = "The company is exposed to commodity prices."
APPLE_RISK = (
    "The Company\u2019s operations and performance depend significantly "
    "on global and regional economic conditions."
)
CAT_RISK = (
    "Our business and the industries we serve are highly sensitive "
    "to global and regional economic conditions."
)


def test_parser_accepts_an_emdash_heading_and_skips_a_split_cross_reference():
    document = """
    <html><body>
    <p>Item 1.</p><p>Business</p><p>4</p>
    <p>Item 1A.</p><p>Risk Factors</p><p>8</p>
    <p>Item 7.</p><p>Management's Discussion</p><p>20</p>
    <p>Item 1—Business</p>
    <p>Costco operates membership warehouses.</p>
    <p>Item 1A—Risk Factors</p>
    <p>The company is exposed to commodity prices.</p>
    <p>Item 7—Management's Discussion and Analysis of Financial Condition and Results of Operations</p>
    <p>Overview</p>
    <p>Net sales increased because of higher traffic. See</p>
    <p>Item 1A. Risk Factors</p>
    <p>."</p>
    <p>Comparable sales rose in the year.</p>
    <p>Item 7A.</p>
    <p>Quantitative and Qualitative Disclosures About Market Risk</p>
    </body></html>
    """
    sections = sections_from_html(document, "10-K")
    assert "Costco operates membership warehouses." in sections["business"]
    assert SENTENCE in sections["risk_factors"]
    assert "Comparable sales rose in the year." in sections["mda"]
    assert "\n4\n" not in sections["business"]


def test_full_document_keeps_text_outside_the_three_sections():
    document = """
    <html><body>
    <ix:hidden><p>us-gaap:Revenues 999</p></ix:hidden>
    <p>Item 1. Business</p>
    <p>The company designs phones.</p>
    <p>Item 1A. Risk Factors</p>
    <p>The company is exposed to commodity prices.</p>
    <p>Item 3. Legal Proceedings</p>
    <p>The company is a defendant in a supply contract case.</p>
    <p>Item 7. Management's Discussion and Analysis</p>
    <p>Net sales increased in the year.</p>
    </body></html>
    """
    text = document_text(document)
    assert "defendant in a supply contract case" in text
    assert "designs phones" in text
    assert "us-gaap:Revenues" not in text
    sections = sections_from_html(document, "10-K")
    assert "defendant in a supply contract case" not in sections["business"]
    assert SENTENCE in sections["risk_factors"]


def test_parser_keeps_the_section_and_skips_the_table_of_contents():
    document = """
    <html><body>
    <p>Item 1A.</p><p>Risk Factors</p><p>9</p>
    <p>Item 1B.</p><p>Unresolved Staff Comments</p><p>19</p>
    <p>Item 1A.</p>
    <p>Risk Factors.</p>
    <p>The company is exposed to commodity prices.</p>
    <p>Item 1B.</p>
    <p>Unresolved Staff Comments</p>
    <p>None.</p>
    </body></html>
    """
    sections = sections_from_html(document, "10-K")
    assert SENTENCE in sections["risk_factors"]
    assert "\n9\n" not in sections["risk_factors"]
    assert sections["risk_factors"].startswith("Item 1A.")


def test_section_file_returns_the_sentence_and_the_item_name(tmp_path: Path):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    filing = _filing()
    write_snapshot(snapshot, pd.DataFrame([filing]), pd.DataFrame(columns=list(FACT_COLUMNS)), {})
    write_section(
        snapshot,
        filing,
        "document",
        "\n".join(
            [
                "Item 1A. Risk Factors",
                SENTENCE,
                "Item 1B. Unresolved Staff Comments",
                "None.",
            ]
        ),
    )

    result = get_filing_section(
        "EX",
        "10-K",
        "risk factors",
        as_of="2025-03-01",
        snapshot=snapshot,
        universe=universe,
    )
    assert result["found"]
    assert result["item"] == "risk_factors"
    assert SENTENCE in result["text"]
    assert result["accession"] == filing["accession"]
    assert result["period_end"] == "2024-12-31"


def test_missing_section_is_not_found(tmp_path: Path):
    universe = tmp_path / "universe.parquet"
    snapshot = tmp_path / "snapshot"
    _universe(universe)
    write_snapshot(
        snapshot,
        pd.DataFrame([_filing()]),
        pd.DataFrame(columns=list(FACT_COLUMNS)),
        {},
    )
    result = get_filing_section(
        "EX",
        "10-K",
        "mda",
        as_of="2025-03-01",
        snapshot=snapshot,
        universe=universe,
    )
    assert not result["found"]
    assert pd.isna(result["text"])
    assert result["accession"] == "0000000001-25-000001"


def test_unknown_item_and_ticker_are_rejected(tmp_path: Path):
    universe = tmp_path / "universe.parquet"
    _universe(universe)
    with pytest.raises(ValueError):
        get_filing_section("EX", "10-K", "price", universe=universe)
    with pytest.raises(KeyError):
        get_filing_section("NOTREAL", "10-K", "business", universe=universe)


def test_apple_and_caterpillar_risk_factors_match_the_filings():
    apple = get_filing_section("AAPL", "10-K", "risk factors", as_of="2026-11-10")
    caterpillar = get_filing_section("CAT", "10-K", "risk factors", as_of="2026-11-10")
    assert apple["found"]
    assert apple["item"] == "risk_factors"
    assert apple["accession"] == "0000320193-26-000026"
    assert APPLE_RISK in apple["text"]
    assert caterpillar["found"]
    assert caterpillar["accession"] == "0000018230-26-000008"
    assert CAT_RISK in caterpillar["text"]
    assert "0000018230-26-000008" not in apple["text"]


def _universe(path: Path) -> None:
    pd.DataFrame(
        [
            {
                "ticker": "EX",
                "name": "Example",
                "asset_class": "equity",
                "cik": "0000000001",
                "filing_tag": "10-K",
                "snapshot_date": "2026-11-10",
            }
        ]
    ).astype("string").to_parquet(path, index=False)


def _filing() -> dict:
    return {
        "cik": "0000000001",
        "ticker": "EX",
        "form": "10-K",
        "filing_date": "2025-02-15",
        "period_of_report": "2024-12-31",
        "fiscal_year": 2024,
        "fiscal_period": "FY",
        "accession": "0000000001-25-000001",
        "primary_document_url": "https://example.test/ex.htm",
    }
