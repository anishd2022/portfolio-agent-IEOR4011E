"""Build the local snapshot for the named tickers.

Usage: python -m agent.fundamental.ingest --ticker AAPL --ticker CAT

EDGAR_IDENTITY (a name and email) is read from .env, or from the shell if already set.
"""

from __future__ import annotations

import argparse
import os
from datetime import date
from pathlib import Path

import pandas as pd

from agent.fundamental.ingest.edgar import fetch_company_facts, fetch_submissions
from agent.fundamental.ingest.parse import parse_company
from agent.fundamental.store.snapshot import snapshot_dir, write_snapshot
from agent.loop import _load_env
from agent.universe import load_universe, lookup_ticker


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write the fundamental snapshot for the named tickers.")
    parser.add_argument("--ticker", action="append", required=True)
    parser.add_argument("--snapshot", type=Path, default=None)
    args = parser.parse_args(argv)
    _load_env()
    identity = os.environ.get("EDGAR_IDENTITY", "").strip()
    if not identity:
        raise SystemExit("Set EDGAR_IDENTITY to a name and email in .env or the shell before downloading.")

    universe = load_universe()
    filing_frames = []
    fact_frames = []
    seen_ciks = set()
    for ticker in args.ticker:
        row = lookup_ticker(universe, ticker)
        if row["cik"] in seen_ciks:
            print(f"{ticker} shares CIK {row['cik']}, already downloaded", flush=True)
            continue
        seen_ciks.add(row["cik"])
        submissions = fetch_submissions(row["cik"], identity)
        facts = fetch_company_facts(row["cik"], identity)
        filings, fact_rows = parse_company(submissions, facts, ticker)
        print(f"{ticker} {len(filings)} filings, {len(fact_rows)} facts", flush=True)
        filing_frames.append(filings)
        fact_frames.append(fact_rows)

    write_snapshot(
        args.snapshot or snapshot_dir(),
        pd.concat(filing_frames, ignore_index=True),
        pd.concat(fact_frames, ignore_index=True),
        {
            "extraction_date": date.today().isoformat(),
            "user_agent": identity,
            "tickers": list(args.ticker),
        },
    )


if __name__ == "__main__":
    main()
