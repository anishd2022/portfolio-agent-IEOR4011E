"""list_filings is the catalog filtered to one ticker."""

import pytest

from agent.fundamental.tools.list_filings import list_filings


def test_apple_index_includes_the_checked_10k_only_for_apple():
    filings = list_filings("AAPL")
    assert set(filings["ticker"]) == {"AAPL"}
    match = filings.loc[filings["accession"] == "0000320193-26-000026"].iloc[0]
    assert match["form"] == "10-K"
    assert match["filing_date"] == "2026-11-03"
    assert match["period_of_report"] == "2026-09-26"
    assert "0000018230-26-000008" not in set(filings["accession"])


def test_unknown_ticker_is_not_listed():
    with pytest.raises(KeyError):
        list_filings("NOTREAL")
