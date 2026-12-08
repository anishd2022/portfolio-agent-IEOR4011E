"""The function the coordinator calls for Quant.

A tool-calling loop chooses the price, risk, and stress tools. Rows, citations, and
gaps are copied from the tool returns. This function does not call another agent,
FRED, Yahoo, or Bloomberg. The rate-sensitivity tool reads the frozen Macro
snapshot locally. Nothing after as_of is read.
"""

from __future__ import annotations

from pathlib import Path

from agent.contract import Citation, Gap, Request, Result
from agent.loop import Tool, live_model, run_tool_loop
from agent.quant.tools.market import correlation, get_price, return_stats
from agent.quant.tools.multiples import compute_multiple
from agent.quant.tools.portfolio import portfolio_risk, portfolio_risk_grid
from agent.quant.tools.report_gap import report_gap
from agent.quant.tools.rate_sensitivity import rate_sensitivity
from agent.quant.tools.stress import SCENARIOS, stress_test

_PROMPT = Path(__file__).resolve().parent / "prompt.md"


def handle(request: Request, snapshot: Path | str | None = None, *, model=None,
           macro_snapshot: Path | str | None = None) -> Result:
    allowed = tuple(request.tickers)
    outcome = run_tool_loop(
        _PROMPT.read_text(),
        _user(request),
        tools(allowed, request.as_of, snapshot, macro_snapshot),
        model if model is not None else live_model(),
    )
    rows: list[dict] = []
    gaps: list[Gap] = []
    for trace in outcome.traces:
        if trace.error is not None:
            continue
        if trace.name == "report_gap":
            gaps.append(Gap(trace.value["kind"], trace.value["name"]))
        else:
            rows.extend(dict(row, tool=trace.name) for row in trace.value)
    text = outcome.text
    if not allowed:
        note = "No ticker was on the request."
        text = f"{text} {note}".strip() if text else note
    return Result(text, tuple(rows), (), tuple(_citations(rows)), tuple(_unique(gaps)))


def tools(allowed: tuple[str, ...], as_of, snapshot=None, macro_snapshot=None) -> list[Tool]:
    """The Quant tool set bound to one request. Exposed so the notebook can run the same tools."""

    def positions(names):
        for name in names:
            if name not in allowed:
                raise ValueError(f"{name} was not on the request.")

    def price(ticker: str, date: str | None = None):
        positions([ticker])
        return get_price(ticker, date, as_of=as_of, snapshot=snapshot)

    def stats(tickers, window: str = "1y", start=None, end=None, benchmark: str = "SPY", risk_free: float = 0.0):
        names = [tickers] if isinstance(tickers, str) else list(tickers)
        positions(names)
        return return_stats(names, window, start, end, benchmark, risk_free, as_of=as_of, snapshot=snapshot)

    def corr(tickers, window: str = "1y", start=None, end=None):
        names = [tickers] if isinstance(tickers, str) else list(tickers)
        positions(names)
        return correlation(names, window, start, end, as_of=as_of, snapshot=snapshot)

    def risk(weights: dict, window: str = "5y", start=None, end=None, confidence: float = 0.95,
             horizon_days: int = 1, method: str = "both", notional: float | None = None):
        positions(list(weights or {}))
        return portfolio_risk(weights, window, start, end, confidence, horizon_days, method, notional,
                              as_of=as_of, snapshot=snapshot)

    def risk_grid(weight_sets: list, window: str = "5y", start=None, end=None, confidence: float = 0.95,
                  horizon_days: int = 1, method: str = "both", notional: float | None = None):
        for weights in weight_sets or []:
            positions(list(weights or {}))
        return portfolio_risk_grid(
            weight_sets, window, start, end, confidence, horizon_days, method, notional,
            as_of=as_of, snapshot=snapshot,
        )

    def stress(weights: dict, scenario: str, factor: str | None = None, shock: float | None = None,
               start=None, end=None, window: str = "5y"):
        positions(list(weights or {}))
        return stress_test(weights, scenario, factor, shock, start, end, window, as_of=as_of, snapshot=snapshot)

    def rate_stress(tickers, shock_bps: float, window: str = "5y", start=None, end=None, weights=None):
        names = [tickers] if isinstance(tickers, str) else list(tickers)
        positions(names)
        return rate_sensitivity(names, shock_bps, window, start, end, weights,
                                as_of=as_of, snapshot=snapshot, macro_snapshot=macro_snapshot)

    def multiple(ticker: str, multiple: str, value: float | None = None, date: str | None = None):
        positions([ticker])
        return compute_multiple(ticker, multiple, value, date, as_of=as_of, snapshot=snapshot)

    window = {"type": "string", "description": "1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, or max"}
    weights = {"type": "object", "additionalProperties": {"type": "number"},
               "description": "{ticker: weight}, summing to 1"}
    names = {"type": "array", "items": {"type": "string"}}
    text, number = {"type": "string"}, {"type": "number"}
    return [
        Tool("get_price", "Adjusted close on a date (or the last trading day before it).",
             _params({"ticker": text, "date": text}, ("ticker",)), price),
        Tool("return_stats", "Total and annualised return, volatility, Sharpe, max drawdown, and beta per ticker.",
             _params({"tickers": names, "window": window, "start": text, "end": text, "benchmark": text,
                      "risk_free": number}, ("tickers",)), stats),
        Tool("correlation", "Pairwise correlation of daily returns.",
             _params({"tickers": names, "window": window, "start": text, "end": text}, ("tickers",)), corr),
        Tool("portfolio_risk", "Portfolio volatility, historical and Monte Carlo VaR and CVaR, and each position's share of risk.",
             _params({"weights": weights, "window": window, "start": text, "end": text, "confidence": number,
                      "horizon_days": {"type": "integer"}, "method": {"type": "string", "enum": ["historical", "monte_carlo", "both"]},
                      "notional": number}, ("weights",)), risk),
        Tool(
            "portfolio_risk_grid",
            "Same metrics as portfolio_risk for many weight mixes in one call. "
            "Use for a grid such as KO 0%..100% in 10% steps with SPY = 1 − KO. "
            "Pass weight_sets as a list of {ticker: weight} objects that each sum to 1. Max 21 mixes.",
            _params(
                {
                    "weight_sets": {"type": "array", "items": weights},
                    "window": window,
                    "start": text,
                    "end": text,
                    "confidence": number,
                    "horizon_days": {"type": "integer"},
                    "method": {"type": "string", "enum": ["historical", "monte_carlo", "both"]},
                    "notional": number,
                },
                ("weight_sets",),
            ),
            risk_grid,
        ),
        Tool("stress_test", "Portfolio impact of a historical scenario or a shock to one market factor.",
             _params({"weights": weights, "scenario": {"type": "string", "enum": ["factor", "custom", *SCENARIOS]},
                      "factor": text, "shock": number, "start": text, "end": text, "window": window},
                     ("weights", "scenario")), stress),
        Tool("rate_sensitivity", "Estimate weekly security-return association with a specified 10-year Treasury yield change in basis points. Uses point-in-time DGS10 and adjusted prices; reports a univariate model and a second model controlling for SPY when available, Newey-West HAC uncertainty, fit, sample dates, and extrapolation. Historical association, not causal or a forecast.",
             _params({"tickers": names, "shock_bps": number, "window": window,
                      "start": text, "end": text, "weights": weights}, ("tickers", "shock_bps")), rate_stress),
        Tool("compute_multiple", "P/E, P/B, dividend yield, or market cap from the price and a supplied filing figure.",
             _params({"ticker": text, "multiple": {"type": "string", "enum": ["pe", "pb", "dividend_yield", "market_cap"]},
                      "value": number, "date": text}, ("ticker", "multiple")), multiple),
        Tool("report_gap", "Record a filing, macro_series, or user_input hole. Do not fill it.",
             _params({"kind": {"type": "string", "enum": ["filing", "macro_series", "user_input"]}, "name": text},
                     ("kind", "name")), report_gap),
    ]


def _user(request: Request) -> str:
    names = ", ".join(request.tickers) if request.tickers else "none"
    as_of = request.as_of if request.as_of is not None else "none"
    return f"Question: {request.question}\nTickers: {names}\nas_of: {as_of}"


def _citations(rows: list[dict]) -> list[Citation]:
    citations, seen = [], set()
    for row in rows:
        if not row.get("found"):
            continue
        concept = row["metric"] + (f" ({row['method']})" if row.get("method") else "")
        source_records = [("price", str(row["ticker"]), str(row.get("snapshot", "")), str(row["end"]))]
        if row.get("weights"):
            source_records.extend(
                ("price", str(ticker), str(row.get("snapshot", "")), str(row["end"]))
                for ticker in row["weights"]
            )
        if row.get("control_tickers"):
            source_records.extend(
                ("price", str(ticker), str(row.get("snapshot", "")), str(row["end"]))
                for ticker in row["control_tickers"]
            )
        if row.get("series") and row.get("citation_points"):
            source_records.extend(
                ("FRED", str(point["series"]), str(row.get("macro_snapshot", "")), str(point["date"]))
                for point in row["citation_points"]
            )
        for source, ticker, snapshot_id, citation_date in source_records:
            citation = Citation(
                source=source,
                ticker=ticker,
                date=citation_date,
                id=snapshot_id,
                form=f"{row['start']}..{row['end']}",
                period_end=str(row["end"]),
                concept=concept,
            )
            key = (citation.source, citation.ticker, citation.concept, citation.form, citation.date)
            if key not in seen:
                seen.add(key)
                citations.append(citation)
    return citations


def _unique(gaps: list[Gap]) -> list[Gap]:
    unique = []
    for gap in gaps:
        if gap not in unique:
            unique.append(gap)
    return unique


def _params(properties: dict, required: tuple[str, ...]) -> dict:
    return {"type": "object", "properties": properties, "required": list(required)}
