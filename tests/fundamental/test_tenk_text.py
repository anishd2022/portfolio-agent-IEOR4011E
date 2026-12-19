"""The 10-K rebuild script reproduces the committed chunks and picks the right filing."""

from pathlib import Path

import pandas as pd

from agent.fundamental.ingest.tenk_text import company_chunks, latest_10k

DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "fundamentals"


def test_chunker_reproduces_the_committed_rows_for_one_company():
    apple = "0000320193"
    committed = pd.read_parquet(DIRECTORY / "chunks.parquet", filters=[("cik", "==", apple)])
    rebuilt = pd.DataFrame(company_chunks(DIRECTORY, apple, committed["name"].iloc[0]))
    assert len(rebuilt) == len(committed) > 0
    for column in ("chunk_id", "item", "text", "period_end"):
        assert rebuilt[column].tolist() == committed[column].tolist(), column


def test_latest_10k_skips_amendments_and_later_filings():
    submissions = {"filings": {"recent": {
        "form": ["10-K", "10-K/A", "10-K", "10-Q"],
        "filingDate": ["2026-12-01", "2026-03-01", "2026-02-18", "2026-05-01"],
        "accessionNumber": ["late", "amended", "0000034088-26-000045", "quarter"],
        "reportDate": ["2026-09-30", "2025-12-31", "2025-12-31", "2026-03-31"],
        "primaryDocument": ["a.htm", "b.htm", "xom-20251231.htm", "c.htm"],
    }}}
    filing = latest_10k(submissions, "0000034088", "XOM", "2026-11-12")
    assert filing["accession"] == "0000034088-26-000045"
    assert filing["period_of_report"] == "2025-12-31"
    assert filing["primary_document_url"].endswith("/34088/000003408826000045/xom-20251231.htm")
    assert latest_10k(submissions, "0000034088", "XOM", "2026-01-01") is None
