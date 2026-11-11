"""Turn SEC submissions and company-facts JSON into the snapshot tables.

A filing dated before 1 Jan 2024 is dropped. A comparison column inside a
filing dated on or after that day is kept, even when the period ended earlier.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime

import pandas as pd

from agent.fundamental.concepts import TAG_TO_CONCEPT
from agent.fundamental.schema import FACT_COLUMNS, FILING_COLUMNS

CUTOFF = date(2024, 1, 1)
STATEMENT_FORMS = frozenset({"10-K", "10-K/A", "10-Q", "10-Q/A"})


def parse_company(
    submissions: dict, facts: dict, ticker: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    cik = _cik(facts.get("cik", submissions.get("cik")))
    filings = _filings(submissions, cik, ticker)
    report_dates = dict(zip(filings["accession"], filings["period_of_report"], strict=True))
    fact_rows, labels = _facts(facts, cik, report_dates)
    _attach_fiscal_period(filings, labels)
    return filings, fact_rows


def _filings(submissions: dict, cik: str, ticker: str) -> pd.DataFrame:
    recent = submissions.get("filings", {}).get("recent", {})
    rows = []
    accession_numbers = recent.get("accessionNumber", [])
    for index, accession in enumerate(accession_numbers):
        form = recent["form"][index]
        filing_date = _iso(recent["filingDate"][index])
        if form not in STATEMENT_FORMS or filing_date is None:
            continue
        if date.fromisoformat(filing_date) < CUTOFF:
            continue
        primary = recent.get("primaryDocument", [None] * len(accession_numbers))[index]
        rows.append(
            {
                "cik": cik,
                "ticker": ticker,
                "form": form,
                "filing_date": filing_date,
                "period_of_report": _iso(recent["reportDate"][index]),
                "fiscal_year": None,
                "fiscal_period": "FY" if form.startswith("10-K") else None,
                "accession": accession,
                "primary_document_url": _document_url(cik, accession, primary),
            }
        )
    frame = _as_filings(rows)
    return frame.sort_values(["filing_date", "accession"]).reset_index(drop=True)


def _facts(
    facts: dict, cik: str, report_dates: dict[str, str | None]
) -> tuple[pd.DataFrame, dict[str, list[tuple[int, str]]]]:
    rows = []
    labels: dict[str, list[tuple[int, str]]] = {accession: [] for accession in report_dates}
    for taxonomy, concepts in facts.get("facts", {}).items():
        if not isinstance(concepts, dict):
            continue
        for tag, payload in concepts.items():
            units = payload.get("units", {}) if isinstance(payload, dict) else {}
            for unit, values in units.items():
                for item in values:
                    kept = _fact_row(item, cik, taxonomy, tag, unit)
                    if kept is None:
                        continue
                    rows.append(kept)
                    _remember_label(labels, report_dates, item, kept["accession"])
    frame = _as_facts(rows)
    if not frame.empty:
        frame = frame.sort_values(
            ["tag", "period_end", "filed", "accession"]
        ).reset_index(drop=True)
    return frame, labels


def _fact_row(item: dict, cik: str, taxonomy: str, tag: str, unit: str) -> dict | None:
    form = item.get("form")
    filed = _iso(item.get("filed"))
    period_end = _iso(item.get("end"))
    if form not in STATEMENT_FORMS or filed is None or period_end is None:
        return None
    if date.fromisoformat(filed) < CUTOFF:
        return None
    value = item.get("val")
    if value is None:
        return None
    accession = item.get("accn")
    if not accession:
        return None
    return {
        "cik": cik,
        "accession": accession,
        "form": form,
        "filed": filed,
        "concept": TAG_TO_CONCEPT.get(tag),
        "tag": tag,
        "taxonomy": taxonomy,
        "unit": unit,
        "value": value,
        "period_start": _iso(item.get("start")),
        "period_end": period_end,
        "frame": item.get("frame") or None,
    }


def _remember_label(
    labels: dict[str, list[tuple[int, str]]],
    report_dates: dict[str, str | None],
    item: dict,
    accession: str,
) -> None:
    if accession not in labels:
        return
    if _iso(item.get("end")) != report_dates.get(accession):
        return
    fiscal_year = item.get("fy")
    fiscal_period = item.get("fp")
    if fiscal_year is None or not fiscal_period:
        return
    labels[accession].append((int(fiscal_year), str(fiscal_period)))


def _attach_fiscal_period(
    filings: pd.DataFrame, labels: dict[str, list[tuple[int, str]]]
) -> None:
    years = []
    periods = []
    for accession, form, current in zip(
        filings["accession"], filings["form"], filings["fiscal_period"], strict=True
    ):
        pairs = labels.get(accession, [])
        year, period = _mode(pairs)
        if str(form).startswith("10-K"):
            annual = [item for item in pairs if item[1] == "FY"]
            if annual:
                year = _mode(annual)[0]
            period = "FY"
        elif period is None:
            period = current
        years.append(year)
        periods.append(period)
    filings["fiscal_year"] = pd.array(years, dtype="Int64")
    filings["fiscal_period"] = pd.Series(periods, dtype="string")


def _mode(pairs: list[tuple[int, str]]) -> tuple[int | None, str | None]:
    if not pairs:
        return None, None
    pair, _count = Counter(pairs).most_common(1)[0]
    return pair


def _as_filings(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=list(FILING_COLUMNS))
    for column in FILING_COLUMNS:
        if column == "fiscal_year":
            continue
        frame[column] = frame[column].astype("string")
    frame["fiscal_year"] = frame["fiscal_year"].astype("Int64")
    return frame


def _as_facts(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=list(FACT_COLUMNS))
    for column in FACT_COLUMNS:
        if column == "value":
            continue
        frame[column] = frame[column].astype("string")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame


def _cik(value: object) -> str:
    digits = "".join(character for character in str(value) if character.isdigit())
    if not digits:
        raise ValueError("company facts did not include a CIK")
    return digits.zfill(10)


def _iso(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none"}:
        return None
    return datetime.strptime(text[:10], "%Y-%m-%d").date().isoformat()


def _document_url(cik: str, accession: str, primary: object) -> str | None:
    if primary is None or str(primary).strip() == "":
        return None
    return (
        "https://www.sec.gov/Archives/edgar/data/"
        f"{int(cik)}/{accession.replace('-', '')}/{primary}"
    )
