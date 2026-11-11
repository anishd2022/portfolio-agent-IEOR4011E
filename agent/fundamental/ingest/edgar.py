"""Download one company's submissions and company facts.

This is the ingest path. Answering a question does not call it.
"""

from __future__ import annotations

import json
import ssl
import urllib.request

import certifi

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
OLDER_SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"


def fetch_submissions(cik: str, identity: str) -> dict:
    payload = _fetch(SUBMISSIONS_URL.format(cik=cik), identity)
    filings = payload.setdefault("filings", {})
    recent = filings.setdefault("recent", {})
    for name in _older_file_names(recent.get("filingDate") or [], filings.get("files") or []):
        extra = _fetch(OLDER_SUBMISSIONS_URL.format(name=name), identity)
        _append_filings(recent, extra)
        oldest = min(recent["filingDate"]) if recent.get("filingDate") else ""
        if oldest <= "2024-01-01":
            break
    return payload


def fetch_company_facts(cik: str, identity: str) -> dict:
    return _fetch(COMPANY_FACTS_URL.format(cik=cik), identity)


def fetch_document(url: str, identity: str) -> str:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": identity, "Accept": "text/html,*/*"},
    )
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, context=context, timeout=120) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def _older_file_names(filing_dates: list[str], files: list[dict]) -> list[str]:
    """Names of older submission files that can still hold a filing on or after the cutoff.

    A busy filer can fill the recent list before 1 Jan 2024. JPMorgan's recent
    list starts in November 2025. The older files are newest first.
    """
    if filing_dates and min(filing_dates) <= "2024-01-01":
        return []
    names = []
    for entry in files:
        if (entry.get("filingTo") or "") < "2024-01-01":
            continue
        name = entry.get("name")
        if name:
            names.append(name)
    return names


def _append_filings(recent: dict, extra: dict) -> None:
    existing = set(recent.get("accessionNumber") or [])
    incoming = extra.get("accessionNumber") or []
    keep = [index for index, accession in enumerate(incoming) if accession not in existing]
    if not keep:
        return
    for key in set(recent) | set(extra):
        left = recent.get(key)
        right = extra.get(key)
        if not isinstance(left, list) and not isinstance(right, list):
            continue
        left = list(left or [])
        right = list(right or [])
        recent[key] = left + [right[index] if index < len(right) else None for index in keep]


def _fetch(url: str, identity: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": identity, "Accept": "application/json"},
    )
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, context=context, timeout=180) as response:
        return json.load(response)
