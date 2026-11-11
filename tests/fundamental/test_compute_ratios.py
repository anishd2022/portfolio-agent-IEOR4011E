"""Ratios are computed from statement lines. A price ratio is refused."""

from pathlib import Path

import pandas as pd
import pytest

from agent.fundamental.store.snapshot import write_snapshot
from agent.fundamental.tools.compute_ratios import compute_ratios

AS_OF = "2026-11-10"


def test_apple_net_margin_matches_the_10k():
    ratios = compute_ratios("AAPL", "fy2026", as_of=AS_OF)
    net = ratios.loc[ratios["ratio"] == "net_margin"].iloc[0]
    assert net["found"]
    assert net["value"] == pytest.approx(132175000000 / 478834000000)
    assert list(ratios["ratio"]) == [
        "gross_margin",
        "operating_margin",
        "net_margin",
        "revenue_growth",
        "current_ratio",
        "debt_to_equity",
        "interest_coverage",
        "roe",
        "roa",
    ]


def test_price_ratios_fail_instead_of_returning_a_number():
    for name in ("P/E", "market cap", "return", "Sharpe"):
        with pytest.raises(ValueError, match="cannot compute"):
            compute_ratios("AAPL", "fy2026", ratio=name, as_of=AS_OF)
    with pytest.raises(TypeError):
        compute_ratios("AAPL", "fy2026", price=100)  # type: ignore[call-arg]


def test_hand_margin_and_growth_from_two_periods(tmp_path: Path):
    filings = pd.DataFrame(
        [
            {
                "cik": "0000000001",
                "ticker": "EX",
                "form": "10-K",
                "filing_date": "2024-02-15",
                "period_of_report": "2023-12-31",
                "fiscal_year": 2023,
                "fiscal_period": "FY",
                "accession": "0000000001-24-000001",
                "primary_document_url": None,
            },
            {
                "cik": "0000000001",
                "ticker": "EX",
                "form": "10-K",
                "filing_date": "2025-02-15",
                "period_of_report": "2024-12-31",
                "fiscal_year": 2024,
                "fiscal_period": "FY",
                "accession": "0000000001-25-000001",
                "primary_document_url": None,
            },
        ]
    )
    filings["fiscal_year"] = filings["fiscal_year"].astype("Int64")
    facts = pd.DataFrame(
        [
            _line("0000000001-24-000001", "Revenues", 100, 2023),
            _line("0000000001-25-000001", "Revenues", 200, 2024),
            _line("0000000001-25-000001", "CostOfRevenue", 50, 2024),
            _line("0000000001-25-000001", "NetIncomeLoss", 20, 2024),
            _line("0000000001-25-000001", "Assets", 80, 2024, start=None),
        ]
    )
    for column in filings.columns:
        if column != "fiscal_year":
            filings[column] = filings[column].astype("string")
    for column in facts.columns:
        if column != "value":
            facts[column] = facts[column].astype("string")
    snapshot = tmp_path / "snapshot"
    universe = tmp_path / "universe.parquet"
    write_snapshot(
        snapshot,
        filings,
        facts,
        {"extraction_date": "2026-11-10", "user_agent": "test", "tickers": ["EX"]},
    )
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
    ).astype("string").to_parquet(universe, index=False)

    ratios = compute_ratios(
        "EX", "fy2024", as_of="2025-03-01", snapshot=snapshot, universe=universe
    )
    gross = ratios.loc[ratios["ratio"] == "gross_margin"].iloc[0]
    growth = ratios.loc[ratios["ratio"] == "revenue_growth"].iloc[0]
    debt = ratios.loc[ratios["ratio"] == "debt_to_equity"].iloc[0]
    assert gross["value"] == pytest.approx((200 - 50) / 200)
    assert growth["value"] == pytest.approx((200 - 100) / 100)
    assert not debt["found"]
    assert pd.isna(debt["value"])


def _line(accession: str, tag: str, value: float, year: int, start: str | None = "set") -> dict:
    concept = {
        "Revenues": "revenue",
        "CostOfRevenue": "cost_of_revenue",
        "NetIncomeLoss": "net_income",
        "Assets": "total_assets",
    }[tag]
    return {
        "cik": "0000000001",
        "accession": accession,
        "form": "10-K",
        "filed": f"{year + 1}-02-15",
        "concept": concept,
        "tag": tag,
        "taxonomy": "us-gaap",
        "unit": "USD",
        "value": value,
        "period_start": f"{year}-01-01" if start == "set" else None,
        "period_end": f"{year}-12-31",
        "frame": None,
    }
