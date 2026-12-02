"""Income statement, balance sheet, or cash flow from the local snapshot."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pandas as pd

from agent.fundamental.concepts import (
    CONCEPT_TAGS,
    INSTANT_CONCEPTS,
    STATEMENTS,
    concept_unit,
)
from agent.fundamental.store.snapshot import read_facts, read_filings
from agent.universe import load_universe, lookup_ticker

ANNUAL_FORMS = frozenset({"10-K", "10-K/A"})
QUARTER_FORMS = frozenset({"10-Q", "10-Q/A"})
ANNUAL_DAYS = (300, 380)
QUARTER_DAYS = (75, 120)
PERIOD_RE = re.compile(r"^fy(\d{4})(?:q([1-4]))?$")

RESULT_COLUMNS = (
    "ticker",
    "statement",
    "concept",
    "tag",
    "value",
    "unit",
    "form",
    "period_start",
    "period_end",
    "filing_date",
    "accession",
    "found",
)


def get_financials(
    ticker: str,
    statement: str,
    period: str,
    as_of: date | str | None = None,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
) -> pd.DataFrame:
    concepts = STATEMENTS.get(statement)
    if concepts is None:
        raise ValueError(f"unknown statement: {statement}")
    as_of_text = _as_of(as_of)
    company = lookup_ticker(load_universe(universe), ticker)
    filings = read_filings(snapshot)
    facts = read_facts(snapshot)
    chosen = _resolve_period(filings, company["cik"], period, as_of_text)
    revenue_order = _tags_by_company_count(facts, CONCEPT_TAGS["revenue"])
    rows = [
        _line(
            facts,
            company["cik"],
            ticker,
            statement,
            concept,
            chosen,
            as_of_text,
            revenue_order if concept == "revenue" else None,
        )
        for concept in concepts
    ]
    return pd.DataFrame(rows, columns=list(RESULT_COLUMNS))


def _resolve_period(
    filings: pd.DataFrame, cik: str, period: str, as_of: str
) -> tuple[str, str] | None:
    rows = filings[(filings["cik"] == cik) & (filings["filing_date"] <= as_of)]
    if period == "latest-annual":
        annual = rows[rows["form"].isin(ANNUAL_FORMS)]
        if annual.empty:
            return None
        return str(annual["period_of_report"].max()), "annual"
    if period == "prior-annual":
        # The fiscal year before latest-annual, whatever the company calls it (MSFT's ends in June).
        ends = sorted(rows.loc[rows["form"].isin(ANNUAL_FORMS), "period_of_report"].dropna().astype(str).unique())
        if len(ends) < 2:
            return None
        return ends[-2], "annual"
    if period == "latest-quarter":
        quarters = rows[rows["form"].isin(QUARTER_FORMS)]
        if quarters.empty:
            return None
        return str(quarters["period_of_report"].max()), "quarter"

    match = PERIOD_RE.match(period)
    if match is None:
        raise ValueError(f"unknown period: {period}")
    year = int(match.group(1))
    quarter = match.group(2)
    if quarter:
        forms = QUARTER_FORMS
        fiscal_period = f"Q{quarter}"
        kind = "quarter"
    else:
        forms = ANNUAL_FORMS
        fiscal_period = "FY"
        kind = "annual"
    years = pd.to_numeric(rows["fiscal_year"], errors="coerce")
    chosen = rows[
        rows["form"].isin(forms)
        & (rows["fiscal_period"] == fiscal_period)
        & (years == year)
    ]
    if chosen.empty:
        return None
    chosen = chosen.sort_values("filing_date")
    return str(chosen.iloc[-1]["period_of_report"]), kind


def _tags_by_company_count(facts: pd.DataFrame, tags: tuple[str, ...]) -> tuple[str, ...]:
    """Order tags by how many companies report them. A tie keeps list order."""
    ranked = []
    for index, tag in enumerate(tags):
        companies = facts.loc[facts["tag"] == tag, "cik"].nunique()
        ranked.append((-int(companies), index, tag))
    ranked.sort()
    return tuple(tag for _count, _index, tag in ranked)


def _line(
    facts: pd.DataFrame,
    cik: str,
    ticker: str,
    statement: str,
    concept: str,
    period: tuple[str, str] | None,
    as_of: str,
    tag_order: tuple[str, ...] | None = None,
) -> dict:
    blank = {
        "ticker": ticker,
        "statement": statement,
        "concept": concept,
        "tag": pd.NA,
        "value": pd.NA,
        "unit": concept_unit(concept),
        "form": pd.NA,
        "period_start": pd.NA,
        "period_end": period[0] if period is not None else pd.NA,
        "filing_date": pd.NA,
        "accession": pd.NA,
        "found": False,
    }
    if period is None:
        return blank
    period_end, kind = period
    candidates = facts[
        (facts["cik"] == cik)
        & (facts["filed"] <= as_of)
        & (facts["period_end"] == period_end)
        & (facts["unit"] == concept_unit(concept))
    ]
    candidates = _keep_duration(candidates, concept, kind)
    chosen = _pick_tag(candidates, concept, tag_order)
    if chosen is None:
        return blank
    return {
        "ticker": ticker,
        "statement": statement,
        "concept": concept,
        "tag": chosen["tag"],
        "value": chosen["value"],
        "unit": chosen["unit"],
        "form": chosen["form"],
        "period_start": chosen["period_start"],
        "period_end": chosen["period_end"],
        "filing_date": chosen["filed"],
        "accession": chosen["accession"],
        "found": True,
    }


def _keep_duration(facts: pd.DataFrame, concept: str, kind: str) -> pd.DataFrame:
    if facts.empty:
        return facts
    if concept in INSTANT_CONCEPTS:
        return facts[facts["period_start"].isna()]
    low, high = ANNUAL_DAYS if kind == "annual" else QUARTER_DAYS
    starts = pd.to_datetime(facts["period_start"], errors="coerce")
    ends = pd.to_datetime(facts["period_end"], errors="coerce")
    days = (ends - starts).dt.days
    return facts[days.between(low, high)]


def _pick_tag(
    facts: pd.DataFrame, concept: str, tag_order: tuple[str, ...] | None = None
) -> pd.Series | None:
    for tag in tag_order or CONCEPT_TAGS[concept]:
        rows = facts[facts["tag"] == tag]
        if rows.empty:
            continue
        rows = rows.sort_values(["filed", "accession"], ascending=[False, False])
        latest = rows[rows["filed"] == rows.iloc[0]["filed"]]
        unframed = latest[latest["frame"].isna()]
        return (unframed if not unframed.empty else latest).iloc[0]
    return None


def _as_of(value: date | str | None) -> str:
    if value is None:
        return date.today().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(value).isoformat()
