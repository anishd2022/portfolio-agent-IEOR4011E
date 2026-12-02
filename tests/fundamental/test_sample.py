"""Twenty-one companies, checked against the inline XBRL in each latest 10-K.

The check opened the primary 10-K and matched the tag and the amount.
"""

import pandas as pd

from agent.fundamental.store.snapshot import read_facts, read_filings
from agent.fundamental.tools.get_financials import get_financials
from agent.fundamental.tools.list_filings import list_filings

CONTRACT = "RevenueFromContractWithCustomerExcludingAssessedTax"
COMMON = "NetIncomeLoss"

# ticker, period, filing date, accession, revenue, revenue tag, net income, net-income tag, assets
CHECKED = [
    ("AAPL", "fy2026", "2026-11-03", "0000320193-26-000026", 478834000000, CONTRACT, 132175000000, COMMON, 404548000000),
    ("AMZN", "fy2025", "2026-02-06", "0001018724-26-000004", 716924000000, CONTRACT, 77670000000, COMMON, 818042000000),
    ("BA", "fy2025", "2026-01-30", "0001628280-26-004357", 89463000000, "Revenues", 2235000000, COMMON, 168235000000),
    ("CAT", "fy2025", "2026-02-13", "0000018230-26-000008", 67589000000, "Revenues", 8884000000, "NetIncomeLossAvailableToCommonStockholdersBasic", 98585000000),
    ("COST", "fy2026", "2026-10-07", "0000909832-26-000093", 303154000000, CONTRACT, 9226000000, COMMON, 89045000000),
    ("CSCO", "fy2026", "2026-09-02", "0000858877-26-000132", 63325000000, CONTRACT, 13267000000, COMMON, 129637000000),
    ("DE", "fy2025", "2025-12-18", "0001104659-25-122321", 45684000000, "Revenues", 5027000000, COMMON, 105996000000),
    ("DIS", "fy2025", "2025-11-13", "0001744489-25-000155", 94425000000, "Revenues", 12404000000, COMMON, 197514000000),
    ("GOOG", "fy2025", "2026-02-05", "0001652044-26-000018", 402836000000, "Revenues", 132170000000, COMMON, 595281000000),
    ("HD", "fy2025", "2026-03-18", "0001628280-26-019436", 164683000000, CONTRACT, 14156000000, COMMON, 105095000000),
    ("JNJ", "fy2025", "2026-02-11", "0000200406-26-000016", 94193000000, CONTRACT, 26804000000, COMMON, 199210000000),
    ("JPM", "fy2025", "2026-02-13", "0001628280-26-008131", 182447000000, "Revenues", 57048000000, COMMON, 4424900000000),
    ("KO", "fy2025", "2026-02-20", "0001628280-26-010047", 47941000000, "Revenues", 13107000000, COMMON, 104816000000),
    ("MSFT", "fy2026", "2026-07-29", "0001193125-26-323660", 331839000000, CONTRACT, 133749000000, COMMON, 758376000000),
    ("NKE", "fy2026", "2026-07-15", "0000320187-26-000088", 46398000000, CONTRACT, 3108000000, COMMON, 38410000000),
    ("NVDA", "fy2026", "2026-02-25", "0001045810-26-000021", 215938000000, "Revenues", 120067000000, COMMON, 206803000000),
    ("PEP", "fy2025", "2026-02-03", "0000077476-26-000007", 93925000000, "Revenues", 8240000000, COMMON, 107399000000),
    ("PFE", "fy2025", "2026-02-26", "0000078003-26-000026", 62579000000, "Revenues", 7771000000, COMMON, 208160000000),
    ("PG", "fy2026", "2026-08-04", "0000080424-26-000103", 87032000000, "Revenues", 16046000000, COMMON, 126521000000),
    ("UNH", "fy2025", "2026-03-02", "0000731766-26-000062", 447567000000, "Revenues", 12056000000, COMMON, 309581000000),
    ("WMT", "fy2026", "2026-03-13", "0000104169-26-000055", 713163000000, "Revenues", 21893000000, COMMON, 284668000000),
]


def test_sample_covers_the_checked_companies_from_2024():
    filings = read_filings()
    assert {ticker for ticker, *_rest in CHECKED} <= set(filings["ticker"])
    assert len(CHECKED) == 21
    assert filings["filing_date"].min() >= "2024-01-01"


def test_exxon_revenue_matches_the_10k():
    income = get_financials("XOM", "income", "latest-annual", as_of="2026-11-10")
    _assert_line(
        income,
        "revenue",
        332238000000,
        "Revenues",
        "0000034088-26-000045",
        "2026-02-18",
    )


def test_checked_lines_match_the_10k():
    for ticker, period, filed, accession, revenue, revenue_tag, net_income, net_tag, assets in CHECKED:
        income = get_financials(ticker, "income", period, as_of=filed)
        balance = get_financials(ticker, "balance_sheet", period, as_of=filed)
        _assert_line(income, "revenue", revenue, revenue_tag, accession, filed)
        _assert_line(income, "net_income", net_income, net_tag, accession, filed)
        _assert_line(balance, "total_assets", assets, "Assets", accession, filed)


def test_walmart_keeps_the_revenues_tag_when_both_exist():
    income = get_financials("WMT", "income", "fy2026", as_of="2026-03-13")
    revenue = income.loc[income["concept"] == "revenue"].iloc[0]
    assert revenue["value"] == 713163000000
    assert revenue["tag"] == "Revenues"
    facts = read_facts()
    other = facts[
        (facts["cik"] == "0000104169")
        & (facts["period_end"] == "2026-01-31")
        & (facts["tag"] == CONTRACT)
        & (facts["value"] == 706413000000)
    ]
    assert not other.empty


def test_bank_and_disney_have_no_consolidated_cost_of_revenue():
    for ticker, period, filed in (("JPM", "fy2025", "2026-02-13"), ("DIS", "fy2025", "2025-11-13")):
        income = get_financials(ticker, "income", period, as_of=filed)
        cost = income.loc[income["concept"] == "cost_of_revenue"].iloc[0]
        assert not cost["found"]


def test_goog_and_googl_read_the_same_filings():
    goog = list_filings("GOOG", as_of="2026-11-10")
    googl = list_filings("GOOGL", as_of="2026-11-10")
    assert set(goog["accession"]) == set(googl["accession"])
    assert "0001652044-26-000018" in set(goog["accession"])
    goog_income = get_financials("GOOG", "income", "fy2025", as_of="2026-02-05")
    googl_income = get_financials("GOOGL", "income", "fy2025", as_of="2026-02-05")
    assert goog_income.loc[goog_income["concept"] == "revenue", "value"].iloc[0] == 402836000000
    assert googl_income.loc[googl_income["concept"] == "revenue", "value"].iloc[0] == 402836000000


def test_jpmorgan_catalog_reaches_2024():
    filings = list_filings("JPM", as_of="2026-11-10")
    assert filings["filing_date"].min() <= "2024-06-01"
    assert "0000019617-24-000225" in set(filings["accession"])


def _assert_line(frame, concept, value, tag, accession, filed):
    row = frame.loc[frame["concept"] == concept].iloc[0]
    assert row["found"], concept
    assert row["value"] == value
    assert row["tag"] == tag
    assert row["accession"] == accession
    assert row["filing_date"] == filed
    assert not pd.isna(row["value"])


def test_total_debt_reads_the_total_each_company_reported():
    # MSFT 10-K FY26 debt note: "Total debt 40,294" (current 9,227 + long-term 31,067).
    expected = {
        "MSFT": (40294000000, "LongTermDebt"),
        "UNH": (77681000000, "DebtLongtermAndShorttermCombinedAmount"),
        "KO": (43941000000, "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"),
    }
    for ticker, (value, tag) in expected.items():
        balance = get_financials(ticker, "balance_sheet", "latest-annual", as_of="2026-11-21")
        debt = balance.loc[balance["concept"] == "total_debt"].iloc[0]
        assert debt["found"] and debt["value"] == value and debt["tag"] == tag, ticker
    # Only current and noncurrent parts are reported; they are not added up.
    caterpillar = get_financials("CAT", "balance_sheet", "latest-annual", as_of="2026-11-21")
    assert not caterpillar.loc[caterpillar["concept"] == "total_debt"].iloc[0]["found"]


def test_prior_annual_is_the_fiscal_year_before_latest_annual():
    # Fiscal years end in June (MSFT), February (HD), November (DE), and September (AAPL).
    expected = {
        "MSFT": ("2025-06-30", 281724000000),
        "HD": ("2025-02-02", 159514000000),
        "DE": ("2024-10-27", 51716000000),
        "AAPL": ("2025-09-27", 416161000000),
    }
    for ticker, (period_end, revenue) in expected.items():
        income = get_financials(ticker, "income", "prior-annual", as_of="2026-11-21")
        line = income.loc[income["concept"] == "revenue"].iloc[0]
        assert (line["period_end"], line["value"]) == (period_end, revenue), ticker
