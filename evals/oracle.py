"""Independent ground truth for the evaluation dataset.

Every value here is computed straight from the frozen data snapshots with plain pandas.
None of the agents' tool functions are imported or called, so the code under test is not
its own oracle. Where a convention had to be chosen (look-back windows, which filing counts
as "latest"), it is written next to the calculation and in the dataset's `convention` field.

Run:  python -m evals.oracle            prints every expected value
      python -m evals.oracle --check    also compares with the agents' tools (a cross-check only)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


# ----------------------------------------------------------------- snapshots

@lru_cache(maxsize=None)
def _facts() -> pd.DataFrame:
    return pd.read_parquet(DATA / "fundamentals" / "facts.parquet")


@lru_cache(maxsize=None)
def _filings() -> pd.DataFrame:
    return pd.read_parquet(DATA / "fundamentals" / "filings.parquet")


@lru_cache(maxsize=None)
def _macro() -> pd.DataFrame:
    return pd.read_parquet(DATA / "macro" / "observations.parquet")


@lru_cache(maxsize=None)
def _prices() -> pd.DataFrame:
    return pd.read_parquet(DATA / "quant" / "prices.parquet")


def snapshot_hashes() -> dict[str, str]:
    """Short hashes of each snapshot's manifest, stored with every run for reproducibility."""
    out = {}
    for name in ("fundamentals", "macro", "quant"):
        path = DATA / name / "manifest.json"
        out[name] = hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else None
    return out


# ----------------------------------------------------------------- fundamentals

REVENUE_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
COST_TAGS = ("CostOfGoodsAndServicesSold", "CostOfRevenue")


def latest_10k(ticker: str, as_of: str) -> pd.Series:
    """Convention: the most recent 10-K filed on or before as_of."""
    rows = _filings()
    rows = rows[(rows.ticker == ticker) & (rows.form == "10-K") & (rows.filing_date <= as_of)]
    if rows.empty:
        raise LookupError(f"no 10-K for {ticker} filed by {as_of}")
    return rows.sort_values("filing_date").iloc[-1]


def annual_fact(ticker: str, tags: tuple[str, ...], as_of: str) -> dict:
    """The full-fiscal-year value of the first tag found in that 10-K, for its own fiscal year."""
    filing = latest_10k(ticker, as_of)
    facts = _facts()
    facts = facts[(facts.accession == filing.accession) & (facts.period_end == filing.period_of_report)]
    for tag in tags:
        rows = facts[facts.tag == tag].copy()
        if rows.empty:
            continue
        if rows.period_start.notna().any():  # keep the ~12-month duration, not a quarter
            start = pd.to_datetime(rows.period_start)
            days = (pd.to_datetime(rows.period_end) - start).dt.days
            rows = rows[(days > 330) & (days < 380)]
        if rows.empty:
            continue
        return {
            "value": float(rows.value.iloc[0]),
            "tag": tag,
            "unit": rows.unit.iloc[0],
            "accession": filing.accession,
            "period_end": filing.period_of_report,
            "fiscal_year": int(filing.fiscal_year) if pd.notna(filing.fiscal_year) else None,
        }
    raise LookupError(f"none of {tags} in {ticker}'s 10-K {filing.accession}")


def revenue(ticker: str, as_of: str) -> dict:
    return annual_fact(ticker, REVENUE_TAGS, as_of)


def gross_margin(ticker: str, as_of: str) -> dict:
    rev = revenue(ticker, as_of)
    cost = annual_fact(ticker, COST_TAGS, as_of)
    return {**rev, "value": (rev["value"] - cost["value"]) / rev["value"],
            "inputs": {"revenue": rev["value"], "cost_of_revenue": cost["value"]}}


def eps_diluted(ticker: str, as_of: str) -> dict:
    return annual_fact(ticker, ("EarningsPerShareDiluted",), as_of)


# ----------------------------------------------------------------- prices

def close_on(ticker: str, as_of: str) -> dict:
    """Convention: the last adjusted close on or before as_of."""
    p = _prices()
    rows = p[(p.ticker == ticker) & (p.date <= pd.Timestamp(as_of))].sort_values("date")
    if rows.empty:
        raise LookupError(f"no price for {ticker} by {as_of}")
    last = rows.iloc[-1]
    return {"value": float(last.close), "date": str(last.date.date())}


def pe_ratio(ticker: str, as_of: str) -> dict:
    """Price on as_of / diluted EPS of the latest 10-K (a trailing, annual-EPS P/E)."""
    price = close_on(ticker, as_of)
    eps = eps_diluted(ticker, as_of)
    return {"value": price["value"] / eps["value"], "inputs": {"price": price, "eps_diluted": eps["value"]},
            "accession": eps["accession"], "period_end": eps["period_end"]}


def _returns(tickers: list[str], as_of: str, years: float) -> pd.DataFrame:
    """Simple daily returns from adjusted closes, on days every ticker traded, in (as_of - years, as_of]."""
    p = _prices()
    stop = pd.Timestamp(as_of)
    begin = stop - pd.Timedelta(days=round(365.25 * years))
    wide = (p[p.ticker.isin(tickers) & (p.date <= stop)]
            .pivot(index="date", columns="ticker", values="close").sort_index().dropna())
    ret = wide.pct_change().dropna()
    return ret[ret.index > begin]


def annualized_volatility(ticker: str, as_of: str, years: float = 1.0) -> dict:
    ret = _returns([ticker], as_of, years)[ticker]
    return {"value": float(ret.std(ddof=1) * np.sqrt(252)), "observations": int(len(ret))}


def total_return(ticker: str, as_of: str, years: float = 1.0) -> dict:
    """Compounded simple daily returns over (as_of - years, as_of], from adjusted closes."""
    ret = _returns([ticker], as_of, years)[ticker]
    return {"value": float(np.prod(1 + ret) - 1), "observations": int(len(ret))}


def historical_var(weights: dict[str, float], as_of: str, years: float = 5.0, confidence: float = 0.95) -> dict:
    """1-day historical VaR of a daily-rebalanced portfolio, as a positive loss fraction."""
    names = list(weights)
    ret = _returns(names, as_of, years)
    port = ret[names].to_numpy() @ np.array([weights[n] for n in names])
    return {"value": float(-np.quantile(port, 1 - confidence)), "observations": int(len(port))}


# ----------------------------------------------------------------- macro (point in time)

def _vintage(series: str, as_of: str) -> pd.DataFrame:
    """Observations as they were known on as_of: realtime interval contains as_of."""
    m = _macro()
    day = pd.Timestamp(as_of)
    rows = m[(m.series == series) & (m.realtime_start <= day)]
    rows = rows[rows.realtime_end.isna() | (rows.realtime_end >= day)]
    return rows.sort_values("date")


def macro_level(series: str, as_of: str) -> dict:
    rows = _vintage(series, as_of)
    last = rows.iloc[-1]
    return {"value": float(last.value), "date": str(last.date.date()), "units": last.units}


def treasury_spread(as_of: str, long: str = "DGS10", short: str = "DGS2") -> dict:
    """Long minus short yield on the latest date both are known (point in time), in percentage points."""
    a = _vintage(long, as_of).set_index("date")["value"]
    b = _vintage(short, as_of).set_index("date")["value"]
    common = a.index.intersection(b.index).max()
    return {"value": float(a[common] - b[common]), "date": str(common.date()), "units": "percentage points"}


def macro_yoy(series: str, as_of: str) -> dict:
    """Latest known month whose same month one year earlier also exists (same vintage), in percent.

    If the latest month's prior-year month is missing (CPI for Oct 2025 was never published),
    a true 12-month change is not available for that month; the result says so in `skipped`.
    """
    rows = _vintage(series, as_of).set_index("date")["value"]
    skipped = []
    for last_date in sorted(rows.index, reverse=True):
        prior_date = last_date - pd.DateOffset(years=1)
        if prior_date in rows.index:
            value = (rows[last_date] / rows[prior_date] - 1) * 100
            return {"value": float(value), "date": str(last_date.date()), "prior_date": str(prior_date.date()),
                    "units": "percent", "skipped_latest_months": skipped}
        skipped.append({"month": str(last_date.date()), "missing_prior": str(prior_date.date())})
    raise LookupError(f"no 12-month pair for {series} as of {as_of}")


# ----------------------------------------------------------------- CLI

@lru_cache(maxsize=None)
def _chunks() -> pd.DataFrame:
    return pd.read_parquet(DATA / "fundamentals" / "chunks.parquet",
                           columns=["chunk_id", "ticker", "form", "filing_date", "accession", "item", "text"])


def filing_passages(ticker: str, contains: str, as_of: str, window: int = 350, limit: int = 10) -> dict:
    """Excerpts of the latest 10-K (filed by as_of) around every mention of a term, read straight from the frozen
    filing text (chunks.parquet). Independent reference evidence for the rubric judge; no agent tool is called."""
    filing = latest_10k(ticker, as_of)
    rows = _chunks()
    rows = rows[(rows["accession"] == filing["accession"])]
    out, seen = [], set()
    for _, row in rows.sort_values("chunk_id", key=lambda c: c.str.split(":").str[-1].astype(int)).iterrows():
        text = " ".join(str(row["text"]).split())
        for m in re.finditer(re.escape(contains), text, re.I):
            lo, hi = max(0, m.start() - window), min(len(text), m.end() + window)
            excerpt = text[lo:hi]
            key = excerpt[:120]
            if key in seen:
                continue
            seen.add(key)
            out.append({"chunk_id": row["chunk_id"], "item": row["item"], "excerpt": excerpt})
            break
        if len(out) >= limit:
            break
    return {"value": None, "accession": filing["accession"], "filing_date": str(filing.get("filing_date", ""))[:10],
            "passages": out}


def cross_check(as_of: str = "2026-11-10") -> list[dict]:
    """Compare oracle values with the agents' own tools. A disagreement is a finding, not a fix:
    the oracle is the reference, and a mismatch is investigated, never resolved by copying the tool."""
    from agent.fundamental.tools.compute_ratios import compute_ratios
    from agent.macro.tools.series import get_macro_observation, macro_change
    from agent.quant.tools.market import return_stats
    from agent.quant.tools.multiples import compute_multiple
    from agent.quant.tools.portfolio import portfolio_risk

    def pick(rows, **match):
        for row in rows:
            if all(row.get(k) == v for k, v in match.items()):
                return row.get("value")
        return None

    gm = compute_ratios("MSFT", "latest-annual", "gross_margin", as_of=as_of)
    checks = [
        ("MSFT gross margin", gross_margin("MSFT", as_of)["value"],
         float(gm[gm["ratio"] == "gross_margin"]["value"].iloc[0]) if "ratio" in gm else None),
        ("KO 1y volatility", annualized_volatility("KO", as_of)["value"],
         pick(return_stats(["KO"], window="1y", as_of=as_of), metric="annualized_volatility")),
        ("JPM P/E", pe_ratio("JPM", as_of)["value"],
         pick(compute_multiple("JPM", "pe", value=eps_diluted("JPM", as_of)["value"], as_of=as_of), metric="pe")),
        ("DGS10 level", macro_level("DGS10", as_of)["value"], pick(get_macro_observation("DGS10", as_of=as_of))),
        ("CPI YoY (%)", macro_yoy("CPIAUCSL", as_of)["value"],
         100 * pick(macro_change("CPIAUCSL", comparison="yoy", as_of=as_of))),
        ("60/40 1d 95% VaR", historical_var({"SPY": 0.6, "TLT": 0.4}, as_of)["value"],
         pick(portfolio_risk({"SPY": 0.6, "TLT": 0.4}, window="5y", method="historical", as_of=as_of), metric="var")),
    ]
    from agent.fundamental.tools.get_financials import get_financials

    def line(ticker, concept):
        frame = get_financials(ticker, "income", "latest-annual", as_of=as_of)
        return float(frame[frame["concept"] == concept]["value"].iloc[0])

    for t in ("AAPL", "MSFT", "NVDA", "KO"):
        checks.append((f"{t} revenue", revenue(t, as_of)["value"], line(t, "revenue")))
    checks.append(("JPM diluted EPS", eps_diluted("JPM", as_of)["value"], line("JPM", "eps_diluted")))
    nv = compute_ratios("NVDA", "latest-annual", "gross_margin", as_of=as_of)
    checks.append(("NVDA gross margin", gross_margin("NVDA", as_of)["value"], float(nv[nv["ratio"] == "gross_margin"]["value"].iloc[0])))
    for t in ("MSFT", "NVDA"):
        stats = return_stats([t], window="1y", as_of=as_of)
        checks.append((f"{t} 1y volatility", annualized_volatility(t, as_of)["value"], pick(stats, metric="annualized_volatility")))
        checks.append((f"{t} 1y total return", total_return(t, as_of)["value"], pick(stats, metric="total_return")))
    checks.append(("UNRATE level", macro_level("UNRATE", as_of)["value"], pick(get_macro_observation("UNRATE", as_of=as_of))))
    from agent.macro.tools.series import treasury_curve
    checks.append(("10y-2y spread", treasury_spread(as_of)["value"], pick(treasury_curve(as_of=as_of))))
    out = []
    for name, oracle, tool in checks:
        gap = None if tool is None else abs(tool - oracle) / max(abs(oracle), 1e-12)
        out.append({"check": name, "oracle": oracle, "tool": tool, "relative_difference": gap})
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    a = "2026-11-10"
    out = {
        "MSFT revenue": revenue("MSFT", a),
        "MSFT gross margin": gross_margin("MSFT", a),
        "KO revenue": revenue("KO", a),
        "KO 1y vol": annualized_volatility("KO", a),
        "JPM P/E": pe_ratio("JPM", a),
        "DGS10": macro_level("DGS10", a),
        "CPI yoy": macro_yoy("CPIAUCSL", a),
        "60/40 VaR": historical_var({"SPY": 0.6, "TLT": 0.4}, a),
        "snapshots": snapshot_hashes(),
    }
    print(json.dumps(out, indent=1, default=str))
    if args.check:
        print(json.dumps(cross_check(a), indent=1, default=str))


if __name__ == "__main__":
    main()
