"""Raw data for config A2: the LLM with the data it needs pasted into its prompt, and no tools.

A2 asks whether tools and agents add anything once the model simply HAS the data. It is a best case
for the model: the slices are picked from the question's own oracle spec (perfect retrieval), but they
are raw inputs (filing facts, price closes, macro observations, filing excerpts), never the computed
answer. The model must still pick the right fact and do the arithmetic itself.

    build(item) -> str   # text block for the prompt
"""

from __future__ import annotations

import pandas as pd

from evals import oracle

PRICE_TAIL_DAYS = 10  # closes shown for a "price on as_of" input


def _fy_facts(ticker: str, as_of: str) -> str:
    """Every full-fiscal-year fact in the latest 10-K filed by as_of (the income-statement-type lines)."""
    filing = oracle.latest_10k(ticker, as_of)
    f = oracle._facts()
    f = f[(f.accession == filing.accession) & (f.period_end == filing.period_of_report)].copy()
    if f.period_start.notna().any():
        days = (pd.to_datetime(f.period_end) - pd.to_datetime(f.period_start)).dt.days
        f = f[days.between(331, 379)]
    f = f.drop_duplicates(["tag", "unit"]).sort_values("tag")
    lines = [f"{r.tag}\t{r.unit}\t{r.value:g}" for r in f.itertuples()]
    head = (f"## {ticker} 10-K, accession {filing.accession}, fiscal year ending {filing.period_of_report} "
            f"(filed {str(filing.filing_date)[:10]}): full-year XBRL facts\ntag\tunit\tvalue")
    return head + "\n" + "\n".join(lines)


def _closes(tickers: list[str], as_of: str, years: float | None = None, tail: int | None = None) -> str:
    p = oracle._prices()
    stop = pd.Timestamp(as_of)
    wide = (p[p.ticker.isin(tickers) & (p.date <= stop)]
            .pivot(index="date", columns="ticker", values="close").sort_index().dropna())
    if years is not None:
        start = stop - pd.Timedelta(days=round(365.25 * years))
        wide = wide[wide.index >= wide.index[wide.index <= start].max()] if (wide.index <= start).any() else wide
    if tail is not None:
        wide = wide.tail(tail)
    cols = list(wide.columns)
    rows = [f"{d.date()}," + ",".join(f"{v:.4f}" for v in row) for d, row in zip(wide.index, wide.to_numpy())]
    span = f"{years:g} year(s)" if years is not None else f"last {len(rows)} trading days"
    return (f"## Adjusted daily closes, {', '.join(cols)}, {span} to {as_of}\ndate," + ",".join(cols)
            + "\n" + "\n".join(rows))


def _macro(series: str, as_of: str, months: int) -> str:
    rows = oracle._vintage(series, as_of).tail(months)
    units = rows.units.iloc[-1] if len(rows) else ""
    body = "\n".join(f"{d.date()},{v:g}" for d, v in zip(rows.date, rows.value))
    return f"## FRED {series} ({units}), observations as known on {as_of}\ndate,value\n{body}"


def _block(spec: dict, as_of: str) -> list[tuple[str, str]]:
    """(key, text) blocks for one oracle spec; keys de-duplicate across specs."""
    fn, args = spec.get("oracle"), dict(spec.get("args") or {})
    t = args.get("ticker")
    if fn in ("revenue", "gross_margin", "eps_diluted"):
        return [(f"facts:{t}", _fy_facts(t, as_of))]
    if fn == "pe_ratio":
        return [(f"facts:{t}", _fy_facts(t, as_of)), (f"tail:{t}", _closes([t], as_of, tail=PRICE_TAIL_DAYS))]
    if fn == "close_on":
        return [(f"tail:{t}", _closes([t], as_of, tail=PRICE_TAIL_DAYS))]
    if fn in ("annualized_volatility", "total_return"):
        y = float(args.get("years", 1.0))
        return [(f"closes:{t}:{y}", _closes([t], as_of, years=y))]
    if fn == "historical_var":
        names = sorted(args["weights"])
        y = float(args.get("years", 5.0))
        return [(f"closes:{','.join(names)}:{y}", _closes(names, as_of, years=y))]
    if fn == "macro_level":
        return [(f"macro:{args['series']}:30", _macro(args["series"], as_of, 30))]
    if fn == "treasury_spread":
        return [(f"macro:{s}:30", _macro(s, as_of, 30)) for s in (args.get("long", "DGS10"), args.get("short", "DGS2"))]
    if fn == "macro_yoy":
        return [(f"macro:{args['series']}:26", _macro(args["series"], as_of, 26))]
    if fn == "filing_passages":
        res = oracle.filing_passages(t, args["contains"], as_of)
        text = "\n\n".join(f"[{p['item']}] {p['excerpt']}" for p in res["passages"])
        return [(f"passages:{t}:{args['contains']}",
                 f"## {t} 10-K excerpts mentioning '{args['contains']}', accession {res['accession']}\n{text}")]
    return []


def _specs(item) -> list[dict]:
    s = item.spec
    out = list(s.get("expected_values") or [])
    for entries in (s.get("component_expected") or {}).values():
        if isinstance(entries, list):
            out += entries
    ref = (s.get("rubric") or {}).get("reference_passages") if isinstance(s.get("rubric"), dict) else None
    ref = ref or s.get("reference_passages")
    if ref:
        out.append(ref)
    return [e for e in out if isinstance(e, dict) and e.get("oracle")]


def build(item) -> str:
    seen: dict[str, str] = {}
    for spec in _specs(item):
        for key, text in _block(spec, item.as_of):
            seen.setdefault(key, text)
    if not seen:
        return "No data files are attached for this question."
    return "\n\n".join(seen.values())
