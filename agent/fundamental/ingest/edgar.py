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


def fetch_submissions(cik: str, identity: str) -> dict:
    return _fetch(SUBMISSIONS_URL.format(cik=cik), identity)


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


def _fetch(url: str, identity: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": identity, "Accept": "application/json"},
    )
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, context=context, timeout=120) as response:
        return json.load(response)
