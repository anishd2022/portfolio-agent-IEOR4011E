"""The function the coordinator calls.

A tool-calling loop chooses the filing tools. Rows, passages, citations, and
gaps are copied from the tool returns. This function does not call Quant,
Macro, or EDGAR, and it does not take a price.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from agent.contract import Citation, Gap, Request, Result
from agent.fundamental.concepts import STATEMENTS
from agent.fundamental.store.snapshot import read_filings
from agent.fundamental.tools.compute_ratios import RATIOS, compute_ratios
from agent.fundamental.tools.get_filing_section import get_filing_section
from agent.fundamental.tools.get_financials import get_financials
from agent.fundamental.tools.list_filings import list_filings
from agent.fundamental.tools.report_gap import KINDS, report_gap
from agent.fundamental.tools.search_filings import search_filings
from agent.loop import Tool, live_model, run_tool_loop

_PROMPT = Path(__file__).resolve().parent / "prompt.md"


def handle(
    request: Request,
    snapshot: Path | str | None = None,
    universe: Path | str | None = None,
    *,
    model=None,
) -> Result:
    allowed = tuple(request.tickers)
    outcome = run_tool_loop(
        _PROMPT.read_text(encoding="utf-8"),
        _user(request),
        _tools(allowed, request.as_of, snapshot, universe),
        model if model is not None else live_model(),
    )
    rows: list[dict] = []
    passages: list[dict] = []
    gaps: list[Gap] = []
    for trace in outcome.traces:
        if trace.error is not None:
            continue
        if trace.name == "report_gap":
            gaps.append(Gap(trace.value["kind"], trace.value["name"]))
        elif trace.name in {"get_filing_section", "search_filings"}:
            passages.extend(_passages(trace.value))
        else:
            rows.extend(_rows(trace.name, trace.value))
    text = outcome.text
    if not allowed:
        note = "No ticker was on the request."
        text = f"{text} {note}".strip() if text else note
    citations = _citations(rows + passages, snapshot)
    return Result(text, tuple(rows), tuple(passages), tuple(citations), tuple(_unique(gaps)))


def _tools(allowed, as_of, snapshot, universe) -> list[Tool]:
    def financials(ticker: str, statement: str, period: str, concept: str | None = None):
        refused = _refused(ticker, allowed)
        if refused:
            raise ValueError(refused)
        if concept and concept not in STATEMENTS.get(statement, ()):
            valid = ", ".join(STATEMENTS.get(statement, ())) or "none"
            raise ValueError(f"unknown concept for {statement}: {concept}. Valid concepts: {valid}")
        frame = get_financials(ticker, statement, period, as_of=as_of, snapshot=snapshot, universe=universe)
        if concept:
            frame = frame.loc[frame["concept"] == concept]
        return _records(frame)

    def ratios(ticker: str, period: str, ratio: str | None = None):
        refused = _refused(ticker, allowed)
        if refused:
            raise ValueError(refused)
        return _records(compute_ratios(ticker, period, ratio=ratio, as_of=as_of, snapshot=snapshot, universe=universe))

    def section(ticker: str, form: str, item: str):
        refused = _refused(ticker, allowed)
        if refused:
            raise ValueError(refused)
        return _record(get_filing_section(ticker, form, item, as_of=as_of, snapshot=snapshot, universe=universe))

    def search(tickers: str | list[str] | tuple[str, ...], query: str, period: str | None = None):
        names = (tickers,) if isinstance(tickers, str) else tuple(tickers)
        for name in names:
            refused = _refused(name, allowed)
            if refused:
                raise ValueError(refused)
        frame = search_filings(names, query, period=period, as_of=as_of, snapshot=snapshot, universe=universe)
        hits = _records(frame)
        for hit in hits:
            hit["found"] = True
        return hits

    def filings(ticker: str):
        refused = _refused(ticker, allowed)
        if refused:
            raise ValueError(refused)
        return _records(list_filings(ticker, as_of=as_of, snapshot=snapshot, universe=universe))

    return [
        Tool("get_financials", "One statement from the filing cache.", _strict(
            {
                "ticker": _string(),
                "statement": _enum(STATEMENTS),
                "period": _string(),
                "concept": _enum(c for concepts in STATEMENTS.values() for c in concepts),
            },
            optional=("concept",),
        ), financials, strict=True),
        Tool("compute_ratios", "Accounting ratios from statement lines. No price and no market multiple.", _strict(
            {"ticker": _string(), "period": _string(), "ratio": _enum(RATIOS)},
            optional=("ratio",),
        ), ratios, strict=True),
        Tool("get_filing_section", "The business, risk factors, or MD&A of one filing.", _strict(
            {"ticker": _string(), "form": _enum(("10-K", "10-Q")), "item": _enum(("business", "risk_factors", "mda"))},
        ), section, strict=True),
        Tool("search_filings", "Quotes from the named companies' filing text.", _params(
            {"tickers": _string(), "query": _string(), "period": _string()},
            ("tickers", "query"),
        ), search),
        Tool("list_filings", "The 10-K and 10-Q index for one company.", _strict(
            {"ticker": _string()},
        ), filings, strict=True),
        Tool("report_gap", "Record a hole: price, macro series, or portfolio math (another agent), user input (ask the user), or a figure the filings do not disclose. Do not fetch it.", _strict(
            {"kind": _enum(KINDS), "name": _string()},
        ), report_gap, strict=True),
    ]


def _user(request: Request) -> str:
    names = ", ".join(request.tickers) if request.tickers else "none"
    as_of = request.as_of if request.as_of is not None else "none"
    return f"Question: {request.question}\nTickers: {names}\nas_of: {as_of}"


def _refused(ticker: str, allowed: tuple[str, ...]) -> str | None:
    if ticker not in allowed:
        return f"{ticker} was not on the request."
    return None


def _rows(name: str, value) -> list[dict]:
    records = value if isinstance(value, list) else [value]
    rows = []
    for record in records:
        row = dict(record)
        if name == "list_filings":
            row["kind"] = "filing"
            row["concept"] = "filing"
            row["period_end"] = row.get("period_of_report")
            row["found"] = True
            row["value"] = None
        elif name == "compute_ratios":
            row["kind"] = "ratio"
        else:
            row["kind"] = "line"
        rows.append(row)
    return rows


def _passages(value) -> list[dict]:
    records = value if isinstance(value, list) else [value]
    passages = []
    for record in records:
        passage = dict(record)
        passage["kind"] = "passage"
        passage["concept"] = passage.get("item")
        passage["found"] = bool(passage.get("found"))
        passages.append(passage)
    return passages


def _citations(rows: list[dict], snapshot: Path | str | None = None) -> list[Citation]:
    citations = []
    seen = set()
    fiscal = None
    for row in rows:
        accession = row.get("accession")
        if not row.get("found") or not accession or pd.isna(accession):
            continue
        if fiscal is None:
            fiscal = _fiscal_periods(snapshot)
        ticker = str(row.get("ticker") or "")
        form = str(row.get("form") or "")
        citation = Citation(
            source="filing",
            ticker=ticker,
            date=str(row.get("filing_date") or ""),
            id=str(accession),
            form=form,
            period_end=str(row.get("period_end") or ""),
            concept=str(row.get("concept") or row.get("ratio") or row.get("item") or ""),
            label=_filing_label(ticker, form, fiscal.get(str(accession))),
        )
        key = (citation.id, citation.concept, citation.period_end)
        if key in seen:
            continue
        seen.add(key)
        citations.append(citation)
    return citations


def _fiscal_periods(snapshot: Path | str | None) -> dict[str, tuple[int, str]]:
    """accession -> (fiscal year, fiscal period) as the SEC reports them (HD's FY2025 ended Feb 2026)."""
    filings = read_filings(snapshot)
    return {
        str(row.accession): (int(row.fiscal_year), str(row.fiscal_period or ""))
        for row in filings.itertuples(index=False)
        if not pd.isna(row.fiscal_year)
    }


def _filing_label(ticker: str, form: str, fiscal: tuple[int, str] | None) -> str:
    """"MSFT 10-K FY26" or "MSFT 10-Q Q1 FY27"; just "MSFT 10-K" if the fiscal year is unknown."""
    if fiscal is None:
        return f"{ticker} {form}".strip()
    year, period = fiscal
    quarter = f" {period}" if form.upper().startswith("10-Q") and period.startswith("Q") else ""
    return f"{ticker} {form}{quarter} FY{year % 100:02d}"


def _unique(gaps: list[Gap]) -> list[Gap]:
    unique = []
    for gap in gaps:
        if gap not in unique:
            unique.append(gap)
    return unique


def _records(frame: pd.DataFrame) -> list[dict]:
    return [_record(row) for _, row in frame.iterrows()]


def _record(row) -> dict:
    return {column: _plain(row[column]) for column in row.index}


def _plain(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        return value
    if hasattr(value, "item"):
        return value.item()
    return value


def _params(properties: dict, required: tuple[str, ...]) -> dict:
    return {"type": "object", "properties": properties, "required": list(required)}


def _strict(properties: dict, optional: tuple[str, ...] = ()) -> dict:
    """A strict schema: every property is required and nothing else is allowed.
    An optional property may be null, and null means "not given"."""
    properties = dict(properties)
    for name in optional:
        prop = dict(properties[name])
        prop["type"] = [prop["type"], "null"]
        if "enum" in prop:
            prop["enum"] = [*prop["enum"], None]
        properties[name] = prop
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _string() -> dict:
    return {"type": "string"}


def _enum(values) -> dict:
    """A string the model must pick from a fixed list. The list is sent with the schema."""
    return {"type": "string", "enum": list(values)}
