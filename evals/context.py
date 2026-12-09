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


def _fy_facts(ticker: str, as_of: str, prior: bool = False) -> str:
    """Every full-fiscal-year fact and year-end balance in the latest 10-K filed by as_of; with prior=True, in the
    prior fiscal year's own 10-K instead (the filing oracle.revenue_growth divides by)."""
    filing = oracle.latest_10k(ticker, as_of)
    if prior:
        f = oracle._filings()
        f = f[(f.ticker == ticker) & (f.form == "10-K") & (f.fiscal_year == filing.fiscal_year - 1)
              & (f.filing_date <= as_of)]
        if f.empty:
            return f"## {ticker}: no prior-year 10-K filed by {as_of}"
        filing = f.sort_values("filing_date").iloc[-1]
    f = oracle._facts()
    f = f[(f.accession == filing.accession) & (f.period_end == filing.period_of_report)].copy()
    # full-year durations (income and cash-flow lines) plus year-end instants (balance-sheet lines)
    days = (pd.to_datetime(f.period_end) - pd.to_datetime(f.period_start)).dt.days
    f = f[f.period_start.isna() | days.between(331, 379)]
    f = f.drop_duplicates(["tag", "unit"]).sort_values("tag")
    lines = [f"{r.tag}\t{r.unit}\t{r.value:g}" for r in f.itertuples()]
    head = (f"## {ticker} 10-K, accession {filing.accession}, fiscal year ending {filing.period_of_report} "
            f"(filed {str(filing.filing_date)[:10]}): full-year XBRL facts and year-end balances\ntag\tunit\tvalue")
    return head + "\n" + "\n".join(lines)


def _closes(tickers: list[str], as_of: str, years: float | None = None, tail: int | None = None) -> str:
    p = oracle._prices()
    stop = pd.Timestamp(as_of)
    wide = (p[p.ticker.isin(tickers) & (p.date <= stop)]
            .pivot(index="date", columns="ticker", values="close").sort_index().dropna())
    if years is not None:  # exactly the oracle's window (same start convention, same common days)
        wide = oracle._closes(list(tickers), as_of, years)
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


def _window(tickers: list[str], start: str, end: str, as_of: str) -> str:
    """Closes from a week before start to a week after end, never past as_of (the model finds the first and last)."""
    p = oracle._prices()
    lo = pd.Timestamp(start) - pd.Timedelta(days=7)
    hi = min(pd.Timestamp(end) + pd.Timedelta(days=7), pd.Timestamp(as_of))
    wide = (p[p.ticker.isin(tickers) & (p.date >= lo) & (p.date <= hi)]
            .pivot(index="date", columns="ticker", values="close").sort_index())
    cols = list(wide.columns)
    rows = [f"{d.date()}," + ",".join("" if pd.isna(v) else f"{v:.4f}" for v in row)
            for d, row in zip(wide.index, wide.to_numpy())]
    return f"## Adjusted daily closes, {', '.join(cols)}, {lo.date()} to {hi.date()}\ndate," + ",".join(cols) + "\n" + "\n".join(rows)


def _ytd(ticker: str, as_of: str) -> str:
    """Closes from mid-December of the prior year to as_of (the base close is the prior year's last)."""
    return _window([ticker], f"{pd.Timestamp(as_of).year - 1}-12-24", as_of, as_of)


def _macro_since(series: str, as_of: str, years: float) -> str:
    """Every observation known on as_of from (years + 1 month) before as_of: enough for a change over `years`."""
    rows = oracle._vintage(series, as_of)
    begin = pd.Timestamp(as_of) - pd.Timedelta(days=round(365.25 * years) + 31)
    rows = rows[rows.date >= begin]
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
    # round 2 bank oracles (raw inputs only, never the computed answer)
    if fn in ("annual_line", "ratio"):
        return [(f"facts:{t}", _fy_facts(t, as_of))]
    if fn == "revenue_growth":
        return [(f"facts:{t}", _fy_facts(t, as_of)), (f"prior:{t}", _fy_facts(t, as_of, prior=True))]
    if fn == "price_multiple":
        return [(f"tail:{t}", _closes([t], as_of, tail=PRICE_TAIL_DAYS))]
    if fn == "ytd_return":
        return [(f"ytd:{t}", _ytd(t, as_of))]
    if fn == "stat":
        y = float(args.get("years", 1.0))
        names = [t, "SPY"] if args.get("metric") == "beta" and t != "SPY" else [t]
        return [(f"closes:{','.join(names)}:{y}", _closes(names, as_of, years=y))]
    if fn == "pair_correlation":
        y = float(args.get("years", 1.0))
        names = [args["a"], args["b"]]
        return [(f"closes:{','.join(names)}:{y}", _closes(names, as_of, years=y))]
    if fn in ("portfolio_tail", "portfolio_vol", "factor_impact"):
        names = list(dict.fromkeys(list(args["weights"]) + ([args["factor"]] if fn == "factor_impact" else [])))
        y = float(args.get("years", 5.0))
        return [(f"closes:{','.join(names)}:{y}", _closes(names, as_of, years=y))]
    if fn == "scenario_return":
        names = list(args["weights"])
        return [(f"window:{','.join(names)}:{args['start']}", _window(names, args["start"], args["end"], as_of))]
    if fn == "macro_change":
        y = float(args.get("years", 1))
        return [(f"since:{args['series']}:{y}", _macro_since(args["series"], as_of, y))]
    if fn in ("gdp_level_usd", "gdp_qoq_annualized"):
        s = args.get("series", "GDPC1")
        return [(f"macro:{s}:12", _macro(s, as_of, 12))]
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
