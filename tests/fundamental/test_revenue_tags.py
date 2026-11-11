"""Two revenue tags in one period. The more common tag across companies wins."""

from pathlib import Path

import pandas as pd

from agent.fundamental.store.snapshot import write_snapshot
from agent.fundamental.tools.get_financials import get_financials

CONTRACT = "RevenueFromContractWithCustomerExcludingAssessedTax"
REVENUES = "Revenues"
AS_OF = "2025-03-01"


def _universe(path: Path, names: list[tuple[str, str]]) -> None:
    pd.DataFrame(
        [
            {
                "ticker": ticker,
                "name": ticker,
                "asset_class": "equity",
                "cik": cik,
                "filing_tag": "10-K",
                "snapshot_date": "2026-11-10",
            }
            for ticker, cik in names
        ]
    ).astype("string").to_parquet(path, index=False)


def _filing(cik: str, ticker: str, accession: str, year: int = 2024) -> dict:
    return {
        "cik": cik,
        "ticker": ticker,
        "form": "10-K",
        "filing_date": f"{year + 1}-02-15",
        "period_of_report": f"{year}-12-31",
        "fiscal_year": year,
        "fiscal_period": "FY",
        "accession": accession,
        "primary_document_url": None,
    }


def _fact(
    cik: str,
    accession: str,
    tag: str,
    value: float,
    year: int = 2024,
    copy: int = 0,
) -> dict:
    # copy=0 is the annual number. Extra copies are the same company and tag
    # on other dates, so a row count would treat them as extra companies.
    if copy == 0:
        start, end, accession_number = f"{year}-01-01", f"{year}-12-31", accession
    else:
        start, end = f"{year}-02-{copy:02d}", f"{year}-03-{copy:02d}"
        accession_number = f"{accession[:-1]}{copy}"
    return {
        "cik": cik,
        "accession": accession_number,
        "form": "10-K",
        "filed": f"{year + 1}-02-15",
        "concept": "revenue",
        "tag": tag,
        "taxonomy": "us-gaap",
        "unit": "USD",
        "value": value,
        "period_start": start,
        "period_end": end,
        "frame": None,
    }


def _write(path: Path, filings: list[dict], facts: list[dict]) -> None:
    filing_frame = pd.DataFrame(filings)
    filing_frame["fiscal_year"] = filing_frame["fiscal_year"].astype("Int64")
    for column in filing_frame.columns:
        if column != "fiscal_year":
            filing_frame[column] = filing_frame[column].astype("string")
    fact_frame = pd.DataFrame(facts)
    for column in fact_frame.columns:
        if column != "value":
            fact_frame[column] = fact_frame[column].astype("string")
    write_snapshot(
        path,
        filing_frame,
        fact_frame,
        {"extraction_date": "2026-11-10", "user_agent": "test", "tickers": []},
    )


def test_more_common_revenue_tag_wins_and_a_single_tag_stays(tmp_path: Path):
    # Three companies use the contract tag once. One company uses Revenues on
    # ten rows. Company count, not row count, decides the winner.
    facts = []
    for index, cik in enumerate(("0000000001", "0000000002", "0000000003"), start=1):
        facts.append(_fact(cik, f"0000000001-25-00000{index}", CONTRACT, 1))
    for copy in range(1, 10):
        facts.append(_fact("0000000004", "0000000004-25-000001", REVENUES, 7, copy=copy))
    facts.append(_fact("0000000004", "0000000004-25-000001", REVENUES, 7))
    facts.append(_fact("0000000005", "0000000005-25-000001", REVENUES, 100))
    facts.append(_fact("0000000005", "0000000005-25-000001", CONTRACT, 999))
    filings = [
        _filing("0000000004", "ONE", "0000000004-25-000001"),
        _filing("0000000005", "BOTH", "0000000005-25-000001"),
    ]
    snapshot = tmp_path / "snapshot"
    universe = tmp_path / "universe.parquet"
    _write(snapshot, filings, facts)
    _universe(universe, [("ONE", "0000000004"), ("BOTH", "0000000005")])

    both = get_financials(
        "BOTH", "income", "fy2024", as_of=AS_OF, snapshot=snapshot, universe=universe
    )
    one = get_financials(
        "ONE", "income", "fy2024", as_of=AS_OF, snapshot=snapshot, universe=universe
    )
    both_revenue = both.loc[both["concept"] == "revenue"].iloc[0]
    one_revenue = one.loc[one["concept"] == "revenue"].iloc[0]
    assert both_revenue["tag"] == CONTRACT
    assert both_revenue["value"] == 999
    assert one_revenue["tag"] == REVENUES
    assert one_revenue["value"] == 7


def test_tied_revenue_tags_follow_the_concept_list(tmp_path: Path):
    facts = [
        _fact("0000000001", "0000000001-25-000001", REVENUES, 1),
        _fact("0000000002", "0000000002-25-000001", CONTRACT, 1),
        _fact("0000000003", "0000000003-25-000001", REVENUES, 100),
        _fact("0000000003", "0000000003-25-000001", CONTRACT, 999),
    ]
    filings = [_filing("0000000003", "BOTH", "0000000003-25-000001")]
    snapshot = tmp_path / "snapshot"
    universe = tmp_path / "universe.parquet"
    _write(snapshot, filings, facts)
    _universe(universe, [("BOTH", "0000000003")])

    revenue = get_financials(
        "BOTH", "income", "fy2024", as_of=AS_OF, snapshot=snapshot, universe=universe
    )
    row = revenue.loc[revenue["concept"] == "revenue"].iloc[0]
    assert row["tag"] == REVENUES
    assert row["value"] == 100
