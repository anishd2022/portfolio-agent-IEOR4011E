"""Rebuild the 10-K text store and chunks.parquet.

    python -m agent.fundamental.ingest.tenk_text download
    python -m agent.fundamental.ingest.tenk_text chunks

download writes data/fundamentals/sections/{cik}/{accession}/document.md for the latest
form 10-K (not 10-K/A) filed on or before --filed-by, for every CIK in data/sp500.csv. A CIK
that already has a document.md is skipped, and a CIK with no 10-K is printed and skipped.
EDGAR_IDENTITY (a name and email) is read from .env or the shell.

chunks cuts every document.md into passages and writes chunks.parquet. Text is cut at each
Item heading and each short heading, then into pieces of at most 180 words with no overlap.
The heading is placed in front of each piece. Text before the first Item heading keeps the
item "document".

This is the procedure used for the committed files (built 2026-11-11 and 2026-11-12, at
commits f0f5950 and eb8e8b2). Those runs were inline scripts. The chunker below is the code
from eb8e8b2. On the committed document.md files it reproduces the committed chunks.parquet.
A new download can differ: SEC primary documents can be replaced, and the 20 pilot filings
were first written with header fields from the facts catalog (fiscal_year, for example).
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from agent.fundamental.ingest.edgar import fetch_document, fetch_submissions
from agent.fundamental.ingest.sections import write_filing_sections
from agent.fundamental.sections import read_section
from agent.fundamental.store.snapshot import snapshot_dir
from agent.loop import _load_env
from agent.universe import load_universe

SP500 = Path(__file__).resolve().parents[3] / "data" / "sp500.csv"
FILED_BY = "2026-11-12"
WORKERS = 4

_ANNUAL_ITEMS = {
    "1": "business",
    "1A": "risk_factors",
    "1B": "unresolved_staff_comments",
    "1C": "cybersecurity",
    "1D": "executive_officers",
    "2": "properties",
    "3": "legal_proceedings",
    "4": "mine_safety",
    "4A": "executive_officers",
    "5": "market_for_equity",
    "6": "reserved",
    "7": "mda",
    "7A": "market_risk",
    "8": "financial_statements",
    "8A": "supplemental_financial_statements",
    "9": "accountant_changes",
    "9A": "controls_and_procedures",
    "9B": "other_information",
    "9C": "foreign_jurisdiction_inspections",
    "10": "directors_and_governance",
    "11": "executive_compensation",
    "12": "security_ownership",
    "13": "related_transactions",
    "14": "accountant_fees",
    "15": "exhibits",
    "16": "form_summary",
}
_ITEM_HEADING = re.compile(r"^Item\s+(\d+[A-Z]?)[.–—\-:]", re.I)
_CHUNK_WORDS = 180


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Rebuild the 10-K text store and chunks.parquet.")
    parser.add_argument("step", choices=("download", "chunks"))
    parser.add_argument("--snapshot", type=Path, default=None, help="default is data/fundamentals")
    parser.add_argument("--filed-by", default=FILED_BY, help="download: latest 10-K filed on or before this date")
    parser.add_argument("--cik", action="append", help="download: only these CIKs (10 digits)")
    parser.add_argument("--out", type=Path, default=None, help="chunks: default is <snapshot>/chunks.parquet")
    args = parser.parse_args(argv)
    directory = args.snapshot or snapshot_dir()
    if args.step == "download":
        download(directory, args.filed_by, args.cik)
    else:
        write_chunks(directory, args.out or directory / "chunks.parquet")


def download(directory: Path, filed_by: str, only: list[str] | None = None) -> None:
    _load_env()
    identity = os.environ.get("EDGAR_IDENTITY", "").strip()
    if not identity:
        raise SystemExit("Set EDGAR_IDENTITY to a name and email in .env or the shell before downloading.")
    by_cik = _sp500_ciks()
    ciks = sorted(only or by_cik)
    jobs = []
    for cik in ciks:
        if any((directory / "sections" / cik).glob("*/document.md")):
            print(f"skip {cik} {by_cik.get(cik)} document.md exists", flush=True)
            continue
        filing = latest_10k(fetch_submissions(cik, identity), cik, sorted(by_cik.get(cik, [""]))[0], filed_by)
        if filing is None:
            print(f"skip {cik} {by_cik.get(cik)} no 10-K", flush=True)
            continue
        jobs.append(filing)
    print(f"download {len(jobs)}", flush=True)

    def one(filing: dict) -> str:
        html = _fetch(filing["primary_document_url"], identity)
        written = write_filing_sections(directory, filing, html)
        return f"ok {filing['ticker']} {filing['accession']}" if written else f"empty {filing['ticker']}"

    failures = []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(one, filing): filing for filing in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            filing = futures[future]
            try:
                line = future.result()
            except Exception as exc:  # noqa: BLE001 - record the filing and keep going
                line = f"fail {filing['ticker']} {filing['accession']} {exc}"
                failures.append(line)
            print(f"{done}/{len(jobs)} {line}", flush=True)
    print(f"failures {len(failures)}", flush=True)


def latest_10k(submissions: dict, cik: str, ticker: str, filed_by: str) -> dict | None:
    """The newest exact form 10-K filed on or before filed_by, as a document.md header."""
    recent = submissions["filings"]["recent"]
    chosen = None
    for index, form in enumerate(recent["form"]):
        filed = recent["filingDate"][index]
        if form == "10-K" and filed <= filed_by and (chosen is None or filed > recent["filingDate"][chosen]):
            chosen = index
    if chosen is None:
        return None
    accession = recent["accessionNumber"][chosen]
    return {
        "cik": cik,
        "ticker": ticker,
        "form": "10-K",
        "filing_date": recent["filingDate"][chosen],
        "period_of_report": recent["reportDate"][chosen] or "",
        "fiscal_year": "",
        "fiscal_period": "FY",
        "accession": accession,
        "primary_document_url": (
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
            f"{accession.replace('-', '')}/{recent['primaryDocument'][chosen]}"
        ),
    }


def write_chunks(directory: Path, out: Path) -> None:
    names = dict(load_universe().drop_duplicates("cik")[["cik", "name"]].itertuples(index=False))
    frames = []
    for cik in sorted(path.name for path in (directory / "sections").iterdir() if path.is_dir()):
        rows = company_chunks(directory, cik, names.get(cik, ""))
        if rows:
            frames.append(pd.DataFrame(rows))
    frame = pd.concat(frames, ignore_index=True)
    frame = frame[["chunk_id"] + [column for column in frame.columns if column != "chunk_id"]]
    frame.to_parquet(out, index=False)
    print(f"rows {len(frame)} ciks {frame['cik'].nunique()} -> {out}", flush=True)


def company_chunks(directory: Path, cik: str, name: str) -> list[dict]:
    rows = []
    for path in _source_files(directory / "sections" / cik):
        fields, body = read_section(path)
        rows.extend(_chunk_section(fields, body, name))
    counts: dict[str, int] = {}
    for row in rows:
        index = counts.get(row["accession"], 0)
        row["chunk_id"] = f"{row['cik']}:{row['accession']}:{index}"
        counts[row["accession"]] = index + 1
    return rows


def _source_files(root: Path) -> list[Path]:
    files = []
    for accession in sorted(path for path in root.iterdir() if path.is_dir()):
        document = accession / "document.md"
        if document.is_file():
            files.append(document)
        else:
            files.extend(sorted(accession.glob("*.md")))
    return files


def _chunk_section(fields: dict[str, str], body: str, name: str) -> list[dict]:
    file_item = fields.get("item", "")
    form = fields.get("form", "")
    heading = file_item
    current = file_item
    blocks: list[tuple[str, str, list[str]]] = []
    words: list[str] = []

    def flush() -> None:
        if words:
            blocks.append((heading, current, words.copy()))
            words.clear()

    for line in body.splitlines():
        text = line.strip()
        if not text:
            continue
        named = _named_item(text, form) if file_item == "document" else None
        if named:
            flush()
            heading = text
            current = named
            continue
        if _heading(text):
            flush()
            heading = text
            continue
        words.extend(text.split())
    flush()

    rows = []
    for block_heading, item_name, block_words in blocks:
        for start in range(0, len(block_words), _CHUNK_WORDS):
            window = block_words[start : start + _CHUNK_WORDS]
            rows.append(
                {
                    "ticker": fields.get("ticker", ""),
                    "cik": fields.get("cik", ""),
                    "name": name,
                    "form": fields.get("form", ""),
                    "filing_date": fields.get("filing_date", ""),
                    "period_end": fields.get("period_of_report", ""),
                    "accession": fields.get("accession", ""),
                    "item": item_name,
                    "text": (block_heading + "\n" + " ".join(window)).strip(),
                }
            )
            if start + _CHUNK_WORDS >= len(block_words):
                break
    return rows


def _heading(line: str) -> bool:
    if len(line) > 90 or len(line.split()) > 12:
        return False
    return line[-1] not in ".!?;:"


def _named_item(line: str, form: str) -> str | None:
    if len(line) > 180:
        return None
    match = _ITEM_HEADING.match(line)
    if not match:
        return None
    number = match.group(1).upper()
    annual = form.upper().startswith("10-K")
    quarterly = form.upper().startswith("10-Q")
    if number == "1A":
        return "risk_factors"
    if number == "2" and quarterly:
        return "mda"
    if annual and number in _ANNUAL_ITEMS:
        return _ANNUAL_ITEMS[number]
    return f"item_{number.lower()}"


def _sp500_ciks() -> dict[str, list[str]]:
    with SP500.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(line for line in handle if not line.startswith("#")))
    by_cik: dict[str, list[str]] = {}
    for row in rows:
        by_cik.setdefault(row["cik"], []).append(row["ticker"])
    return by_cik


def _fetch(url: str, identity: str) -> str:
    for attempt in range(3):
        try:
            return fetch_document(url, identity)
        except Exception:  # noqa: BLE001 - retry; the fourth attempt raises
            time.sleep(1.5 * (attempt + 1))
    return fetch_document(url, identity)


if __name__ == "__main__":
    main()
