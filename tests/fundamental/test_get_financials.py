"""Hand-checked lines from the two fixture 10-Ks.

Apple's fiscal 2026 10-K, accession 0000320193-26-000026, filed 2026-11-03:
net sales 478,834 million, net income 132,175 million, total assets 404,548 million.
The revenue tag on that statement is RevenueFromContractWithCustomerExcludingAssessedTax.

Caterpillar's fiscal 2025 10-K, accession 0000018230-26-000008, filed 2026-02-13:
revenues 67,589 million, profit attributable to common stockholders 8,884 million,
total assets 98,585 million. The revenue tag is Revenues. Caterpillar does not
report NetIncomeLoss; the 8,884 line is NetIncomeLossAvailableToCommonStockholdersBasic.
"""

import pandas as pd
import pytest

from agent.fundamental.concepts import STATEMENTS
from agent.fundamental.store.snapshot import read_filings
from agent.fundamental.tools.get_financials import get_financials

AS_OF = "2026-11-10"


def _line(frame: pd.DataFrame, concept: str) -> pd.Series:
    rows = frame.loc[frame["concept"] == concept]
    assert len(rows) == 1
    return rows.iloc[0]


def test_apple_lines_match_the_10k():
    income = get_financials("AAPL", "income", "fy2026", as_of=AS_OF)
    balance = get_financials("AAPL", "balance_sheet", "fy2026", as_of=AS_OF)
    revenue = _line(income, "revenue")
    net_income = _line(income, "net_income")
    assets = _line(balance, "total_assets")

    assert revenue["value"] == 478834000000
    assert revenue["tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert revenue["accession"] == "0000320193-26-000026"
    assert revenue["form"] == "10-K"
    assert revenue["filing_date"] == "2026-11-03"
    assert revenue["period_end"] == "2026-09-26"

    assert net_income["value"] == 132175000000
    assert net_income["tag"] == "NetIncomeLoss"
    assert net_income["accession"] == revenue["accession"]

    assert assets["value"] == 404548000000
    assert assets["tag"] == "Assets"
    assert assets["accession"] == revenue["accession"]
    assert assets["period_end"] == "2026-09-26"
    assert pd.isna(assets["period_start"])


def test_caterpillar_uses_the_revenues_tag():
    income = get_financials("CAT", "income", "fy2025", as_of=AS_OF)
    balance = get_financials("CAT", "balance_sheet", "fy2025", as_of=AS_OF)
    revenue = _line(income, "revenue")
    net_income = _line(income, "net_income")
    assets = _line(balance, "total_assets")

    assert revenue["value"] == 67589000000
    assert revenue["tag"] == "Revenues"
    assert revenue["accession"] == "0000018230-26-000008"
    assert revenue["form"] == "10-K"
    assert revenue["filing_date"] == "2026-02-13"
    assert revenue["period_end"] == "2025-12-31"

    assert net_income["value"] == 8884000000
    assert net_income["tag"] == "NetIncomeLossAvailableToCommonStockholdersBasic"
    assert assets["value"] == 98585000000
    assert assets["tag"] == "Assets"
    assert assets["period_end"] == "2025-12-31"
    # The 10-Q filed 2026-11-04 reprints this year-end balance sheet.
    assert assets["accession"] == "0000018230-26-000057"
    assert assets["form"] == "10-Q"
    assert assets["filing_date"] == "2026-11-04"


def test_get_financials_does_not_return_a_price_yield_or_macro_series():
    income = get_financials("AAPL", "income", "fy2026", as_of=AS_OF)
    assert set(income["concept"]) == set(STATEMENTS["income"])
    banned = {"price", "yield", "dividend_yield", "treasury", "fed_funds", "gdp"}
    assert banned.isdisjoint(income["concept"])
    with pytest.raises(ValueError, match="unknown statement"):
        get_financials("AAPL", "price", "fy2026", as_of=AS_OF)


def test_filing_catalog_records_the_fiscal_period():
    filings = read_filings()
    apple = filings.loc[filings["accession"] == "0000320193-26-000026"].iloc[0]
    caterpillar = filings.loc[filings["accession"] == "0000018230-26-000008"].iloc[0]
    quarter = filings.loc[filings["accession"] == "0000320193-26-000020"].iloc[0]
    assert apple["fiscal_year"] == 2026
    assert apple["fiscal_period"] == "FY"
    assert apple["ticker"] == "AAPL"
    assert caterpillar["fiscal_year"] == 2025
    assert caterpillar["fiscal_period"] == "FY"
    assert quarter["form"] == "10-Q"
    assert quarter["fiscal_year"] == 2026
    assert quarter["fiscal_period"] == "Q3"
