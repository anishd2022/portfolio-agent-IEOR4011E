"""Turn a 10-K or 10-Q into section Markdown.

The table of contents lists each item in a few lines. The section itself runs
until the next item. The longer span is the section.

Usage:
  python -m agent.fundamental.ingest.sections --ticker AAPL --accession 0000320193-26-000026 --html primary.htm

Without --html, EDGAR_IDENTITY is read from .env or the shell.
"""

from __future__ import annotations

import argparse
import html
import os
import re
from collections import Counter
from pathlib import Path

from agent.fundamental.ingest.edgar import fetch_document
from agent.fundamental.sections import write_section
from agent.fundamental.store.snapshot import read_filings, snapshot_dir
from agent.loop import _load_env

_ITEM = re.compile(r"^Item\s+(\d+[A-Z]?)[.\u2013\u2014\-:](?:\s*\S.*)?$", re.I)
_PAGE = re.compile(r"^\d+$")
_FOOTER = re.compile(r"Form 10-[KQ]\s*\|\s*\d+\s*$", re.I)

# 10-K item numbers. A 10-Q has no business section, and its MD&A is Item 2.
_TEN_K = {"business": "1", "risk_factors": "1A", "mda": "7"}
_TEN_Q = {"risk_factors": "1A", "mda": "2"}


def sections_from_html(document: str, form: str) -> dict[str, str]:
    return sections_from_lines(_lines(document), form)


def sections_from_lines(lines: list[str], form: str) -> dict[str, str]:
    name = form.strip().upper()
    if name.startswith("10-K"):
        wanted = _TEN_K
    elif name.startswith("10-Q"):
        wanted = _TEN_Q
    else:
        raise ValueError(f"unknown form: {form}")

    counts = Counter(lines)
    headings = [
        (index, number)
        for index, _line in enumerate(lines)
        if (number := _is_heading(lines, index, counts))
    ]
    found: dict[str, str] = {}
    for item, number in wanted.items():
        span = _longest_span(headings, number, lines)
        if span is None:
            continue
        start, end = span
        body = "\n".join(line for line in lines[start:end] if _keep(line)).strip()
        if body:
            found[item] = body
    return found


def document_text(document: str) -> str:
    """Visible text of the primary document.

    The hidden XBRL block is dropped. Those facts are stored in facts.parquet.
    Page numbers and the other items stay.
    """
    text = re.sub(r"(?is)<(script|style|ix:header|ix:hidden)\b[^>]*>[\s\S]*?</\1>", " ", document)
    return "\n".join(_lines(text)).strip()


def write_filing_sections(directory: Path | str, filing, document: str) -> list[Path]:
    full = document_text(document)
    if not full:
        return []
    return [write_section(directory, filing, "document", full)]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write section Markdown for one filing in the snapshot.")
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--accession", required=True)
    parser.add_argument("--html", type=Path, default=None)
    parser.add_argument("--snapshot", type=Path, default=None)
    args = parser.parse_args(argv)

    directory = args.snapshot or snapshot_dir()
    filings = read_filings(directory)
    rows = filings[(filings["ticker"] == args.ticker) & (filings["accession"] == args.accession)]
    if rows.empty:
        raise SystemExit(f"{args.ticker} {args.accession} is not in the filing catalog.")
    filing = rows.iloc[0]
    if args.html is not None:
        document = args.html.read_text(encoding="utf-8", errors="replace")
    else:
        _load_env()
        identity = os.environ.get("EDGAR_IDENTITY", "").strip()
        if not identity:
            raise SystemExit("Set EDGAR_IDENTITY to a name and email in .env or the shell before downloading.")
        document = fetch_document(str(filing["primary_document_url"]), identity)

    for path in write_filing_sections(directory, filing, document):
        print(path)


def _lines(document: str) -> list[str]:
    text = re.sub(r"(?is)<(script|style)[\s\S]*?</\1>", " ", document)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|h\d|li|table)>", "\n", text)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = html.unescape(text)
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if line:
            lines.append(line)
    return lines


def _item_number(line: str) -> str | None:
    if len(line) > 180:
        return None
    match = _ITEM.match(line)
    if not match:
        return None
    return match.group(1).upper()


_CONTINUATION = set('.,;:\'"”’!?\u2012\u2013\u2014\u2212-')


def _continues(line: str) -> bool:
    first = line[:1]
    return first.islower() or first in _CONTINUATION


def _is_heading(lines: list[str], index: int, counts: Counter) -> str | None:
    number = _item_number(lines[index])
    if number is None:
        return None
    # A cross-reference split across a page header continues with a lowercase word or leftover punctuation.
    if index + 1 < len(lines) and _continues(lines[index + 1]):
        return None
    nxt = _following(lines, index, counts)
    if nxt and _continues(nxt):
        return None
    return number


def _following(lines: list[str], index: int, counts: Counter) -> str:
    for cursor in range(index + 1, min(index + 8, len(lines))):
        line = lines[cursor]
        if not _keep(line):
            continue
        if len(line) < 40 and counts[line] >= 10:
            continue
        return line
    return ""


def _longest_span(headings: list[tuple[int, str]], number: str, lines: list[str]) -> tuple[int, int] | None:
    starts = [index for index, item in headings if item == number]
    if not starts:
        return None
    indexes = [index for index, _ in headings]
    best: tuple[int, int] | None = None
    best_length = -1
    for start in starts:
        later = [index for index in indexes if index > start]
        end = later[0] if later else len(lines)
        # The table of contents lists the item first. On a tie, keep the later span.
        body = "\n".join(line for line in lines[start:end] if _keep(line))
        if len(body) >= best_length:
            best = (start, end)
            best_length = len(body)
    return best


def _keep(line: str) -> bool:
    if _PAGE.fullmatch(line):
        return False
    if line.lower() == "table of contents":
        return False
    if _FOOTER.search(line):
        return False
    return True


if __name__ == "__main__":
    main()
