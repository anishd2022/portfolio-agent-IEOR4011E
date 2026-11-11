"""Parser rules that do not need the SEC."""

from pathlib import Path

import pandas as pd

from agent.fundamental.ingest.parse import parse_company
from agent.fundamental.store.snapshot import read_facts, write_snapshot
from agent.fundamental.tools.get_financials import get_financials


def _company(filings: list[dict], facts: list[dict]) -> tuple[dict, dict]:
    submissions = {
        "cik": 1,
        "filings": {
            "recent": {
                "accessionNumber": [row["accession"] for row in filings],
                "filingDate": [row["filed"] for row in filings],
                "reportDate": [row["report"] for row in filings],
                "form": [row["form"] for row in filings],
                "primaryDocument": [row.get("document", "example.htm") for row in filings],
            }
        },
    }
    grouped: dict[str, dict] = {}
    for fact in facts:
        units = grouped.setdefault(fact["tag"], {"units": {}})
        units["units"].setdefault(fact["unit"], []).append(
            {
                "start": fact.get("start"),
                "end": fact["end"],
                "val": fact["val"],
                "accn": fact["accession"],
                "fy": fact["fy"],
                "fp": fact["fp"],
                "form": fact["form"],
                "filed": fact["filed"],
                "frame": fact.get("frame"),
            }
        )
    company_facts = {"cik": 1, "entityName": "Example Co", "facts": {"us-gaap": grouped}}
    return submissions, company_facts


def _universe(path: Path) -> None:
    pd.DataFrame(
        [
            {
                "ticker": "EX",
                "name": "Example Co",
                "asset_class": "equity",
                "cik": "0000000001",
                "filing_tag": "10-K",
                "snapshot_date": "2026-11-10",
            }
        ]
    ).astype("string").to_parquet(path, index=False)


def test_old_filing_is_dropped_and_prior_year_column_is_kept():
    submissions, facts = _company(
        filings=[
            {
                "accession": "0000000001-23-000001",
                "filed": "2023-02-01",
                "report": "2022-12-31",
                "form": "10-K",
            },
            {
                "accession": "0000000001-24-000001",
                "filed": "2024-02-15",
                "report": "2023-12-31",
                "form": "10-K",
            },
        ],
        facts=[
            {
                "tag": "Revenues",
                "unit": "USD",
                "start": "2022-01-01",
                "end": "2022-12-31",
                "val": 10,
                "accession": "0000000001-23-000001",
                "fy": 2022,
                "fp": "FY",
                "form": "10-K",
                "filed": "2023-02-01",
            },
            {
                "tag": "Revenues",
                "unit": "USD",
                "start": "2022-01-01",
                "end": "2022-12-31",
                "val": 10,
                "accession": "0000000001-24-000001",
                "fy": 2023,
                "fp": "FY",
                "form": "10-K",
                "filed": "2024-02-15",
            },
            {
                "tag": "Revenues",
                "unit": "USD",
                "start": "2023-01-01",
                "end": "2023-12-31",
                "val": 12,
                "accession": "0000000001-24-000001",
                "fy": 2023,
                "fp": "FY",
                "form": "10-K",
                "filed": "2024-02-15",
            },
        ],
    )
    filings, fact_rows = parse_company(submissions, facts, "EX")
    assert list(filings["accession"]) == ["0000000001-24-000001"]
    assert fact_rows["filed"].min() >= "2024-01-01"
    prior = fact_rows[fact_rows["period_end"] == "2022-12-31"]
    assert len(prior) == 1
    assert prior.iloc[0]["filed"] == "2024-02-15"
    assert prior.iloc[0]["value"] == 10


def test_as_of_uses_the_filing_that_was_already_public(tmp_path: Path):
    submissions, facts = _company(
        filings=[
            {
                "accession": "0000000001-24-000010",
                "filed": "2024-05-01",
                "report": "2024-03-31",
                "form": "10-Q",
            },
            {
                "accession": "0000000001-25-000010",
                "filed": "2025-02-01",
                "report": "2024-12-31",
                "form": "10-K",
            },
        ],
        facts=[
            {
                "tag": "Revenues",
                "unit": "USD",
                "start": "2024-01-01",
                "end": "2024-03-31",
                "val": 100,
                "accession": "0000000001-24-000010",
                "fy": 2024,
                "fp": "Q1",
                "form": "10-Q",
                "filed": "2024-05-01",
            },
            {
                "tag": "Revenues",
                "unit": "USD",
                "start": "2024-01-01",
                "end": "2024-03-31",
                "val": 110,
                "accession": "0000000001-25-000010",
                "fy": 2024,
                "fp": "FY",
                "form": "10-K",
                "filed": "2025-02-01",
            },
            {
                "tag": "Revenues",
                "unit": "USD",
                "start": "2024-01-01",
                "end": "2024-12-31",
                "val": 400,
                "accession": "0000000001-25-000010",
                "fy": 2024,
                "fp": "FY",
                "form": "10-K",
                "filed": "2025-02-01",
            },
        ],
    )
    filings, fact_rows = parse_company(submissions, facts, "EX")
    assert set(fact_rows["accession"]) == {
        "0000000001-24-000010",
        "0000000001-25-000010",
    }
    snapshot = tmp_path / "snapshot"
    universe = tmp_path / "universe.parquet"
    write_snapshot(
        snapshot,
        filings,
        fact_rows,
        {"extraction_date": "2026-11-10", "user_agent": "test", "tickers": ["EX"]},
    )
    _universe(universe)

    early = get_financials(
        "EX",
        "income",
        "fy2024q1",
        as_of="2024-06-01",
        snapshot=snapshot,
        universe=universe,
    )
    late = get_financials(
        "EX",
        "income",
        "fy2024q1",
        as_of="2025-03-01",
        snapshot=snapshot,
        universe=universe,
    )
    early_revenue = early.loc[early["concept"] == "revenue"].iloc[0]
    late_revenue = late.loc[late["concept"] == "revenue"].iloc[0]
    assert early_revenue["value"] == 100
    assert early_revenue["accession"] == "0000000001-24-000010"
    assert late_revenue["value"] == 110
    assert late_revenue["accession"] == "0000000001-25-000010"
    missing = early.loc[early["concept"] == "cost_of_revenue"].iloc[0]
    assert not missing["found"]
    assert pd.isna(missing["value"])


def test_real_snapshot_keeps_a_prior_year_column_from_a_2024_filing():
    facts = read_facts()
    assert facts["filed"].min() >= "2024-01-01"
    prior = facts[
        (facts["cik"] == "0000320193")
        & (facts["tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax")
        & (facts["period_end"] == "2023-09-30")
        & (facts["filed"] == "2024-11-01")
        & (facts["value"] == 383285000000)
    ]
    assert len(prior) == 1
    assert prior.iloc[0]["accession"] == "0000320193-24-000123"
