"""Older submission files fill a recent list that never reaches 1 Jan 2024."""

from agent.fundamental.ingest.edgar import _append_filings, _older_file_names


def test_recent_list_that_reaches_the_cutoff_does_not_read_older_files():
    files = [{"name": "CIK-submissions-001.json", "filingTo": "2023-12-01"}]
    assert _older_file_names(["2015-10-05", "2026-11-09"], files) == []


def test_busy_filer_reads_older_files_through_the_cutoff():
    files = [
        {"name": "CIK-submissions-001.json", "filingTo": "2025-11-05"},
        {"name": "CIK-submissions-019.json", "filingTo": "2024-01-30"},
        {"name": "CIK-submissions-020.json", "filingTo": "2023-12-24"},
    ]
    assert _older_file_names(["2025-11-07"], files) == [
        "CIK-submissions-001.json",
        "CIK-submissions-019.json",
    ]


def test_older_file_appends_new_accessions_once():
    recent = {
        "accessionNumber": ["0000000001-26-000001"],
        "form": ["10-K"],
        "filingDate": ["2026-02-13"],
    }
    extra = {
        "accessionNumber": ["0000000001-26-000001", "0000000001-24-000008"],
        "form": ["10-Q", "10-K"],
        "filingDate": ["2026-02-13", "2024-02-15"],
    }
    _append_filings(recent, extra)
    assert recent["accessionNumber"] == [
        "0000000001-26-000001",
        "0000000001-24-000008",
    ]
    assert recent["form"] == ["10-K", "10-K"]
    assert recent["filingDate"] == ["2026-02-13", "2024-02-15"]
