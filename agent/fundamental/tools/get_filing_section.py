"""One narrative section of one filing, cut from document.md."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from agent.fundamental.ingest.sections import sections_from_lines
from agent.fundamental.sections import read_section, section_path
from agent.fundamental.store.snapshot import snapshot_dir
from agent.fundamental.tools.get_financials import _as_of
from agent.fundamental.tools.list_filings import list_filings

_ITEMS = {
    "business": "business",
    "risk factors": "risk_factors",
    "risk_factors": "risk_factors",
    "mda": "mda",
    "md&a": "mda",
}

_COLUMNS = (
    "ticker",
    "item",
    "form",
    "filing_date",
    "period_end",
    "accession",
    "text",
    "found",
)


def get_filing_section(
    ticker: str,
    form: str,
    item: str,
    as_of: date | str | None = None,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
) -> pd.Series:
    item_name = _item(item)
    forms = _forms(form)
    filings = list_filings(ticker, as_of=_as_of(as_of), snapshot=snapshot, universe=universe)
    rows = filings[filings["form"].isin(forms)]
    if rows.empty:
        return _missing(ticker, item_name, forms[0])

    filing = rows.iloc[-1]
    directory = snapshot_dir() if snapshot is None else Path(snapshot)
    path = section_path(directory, str(filing["cik"]), str(filing["accession"]), "document")
    if not path.is_file():
        return _missing(ticker, item_name, str(filing["form"]), filing)

    fields, body = read_section(path)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    text = sections_from_lines(lines, str(filing["form"])).get(item_name)
    if not text:
        return _missing(ticker, item_name, str(filing["form"]), filing)
    return pd.Series(
        {
            "ticker": fields.get("ticker") or ticker,
            "item": item_name,
            "form": fields.get("form") or str(filing["form"]),
            "filing_date": fields.get("filing_date") or str(filing["filing_date"]),
            "period_end": fields.get("period_of_report") or str(filing["period_of_report"]),
            "accession": fields.get("accession") or str(filing["accession"]),
            "text": text,
            "found": True,
        }
    )


def _item(item: str) -> str:
    name = _ITEMS.get(item.strip().lower())
    if name is None:
        raise ValueError(f"unknown item: {item}")
    return name


def _forms(form: str) -> tuple[str, ...]:
    name = form.strip().upper()
    if name in {"10-K", "10K"}:
        return ("10-K", "10-K/A")
    if name in {"10-Q", "10Q"}:
        return ("10-Q", "10-Q/A")
    if name in {"10-K/A", "10-Q/A"}:
        return (name,)
    raise ValueError(f"unknown form: {form}")


def _missing(ticker: str, item: str, form: str, filing=None) -> pd.Series:
    values = {
        "ticker": ticker,
        "item": item,
        "form": form,
        "filing_date": pd.NA,
        "period_end": pd.NA,
        "accession": pd.NA,
        "text": pd.NA,
        "found": False,
    }
    if filing is not None:
        values["form"] = str(filing["form"])
        values["filing_date"] = str(filing["filing_date"])
        values["period_end"] = str(filing["period_of_report"])
        values["accession"] = str(filing["accession"])
    return pd.Series(values).reindex(_COLUMNS)
