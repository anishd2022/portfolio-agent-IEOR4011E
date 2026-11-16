"""Single-instrument market numbers: a price, return statistics, correlations."""

from __future__ import annotations

import numpy as np
import pandas as pd

from agent.quant.tools import _data as d

DEFAULT_BENCHMARK = "SPY"


def get_price(ticker: str, date: str | None = None, as_of=None, snapshot=None) -> list[dict]:
    """The adjusted close on `date`, or on the last trading day before it."""
    stop = d.end_date(as_of, snapshot)
    if date:
        stop = min(pd.Timestamp(date), stop)
    d.fill_gaps([ticker], stop - pd.Timedelta(days=14), stop, snapshot)
    frame = d.prices(snapshot)
    series = frame.loc[(frame["ticker"] == ticker) & (frame["date"] <= stop)]
    if frame.loc[frame["ticker"] == ticker].empty:
        raise ValueError(f"no prices in the snapshot for: {ticker}")
    if series.empty:
        return [d.row("price", ticker, "close", None, None, stop, stop, 0, snapshot)]
    last = series.iloc[-1]
    return [
        d.row(
            "price", ticker, "close", float(last["close"]), d.num(float(last["close"])),
            last["date"], last["date"], 1, snapshot, source=str(last["source"]),
        )
    ]


def return_stats(
    tickers,
    window: str = "1y",
    start: str | None = None,
    end: str | None = None,
    benchmark: str = DEFAULT_BENCHMARK,
    risk_free: float = 0.0,
    as_of=None,
    snapshot=None,
) -> list[dict]:
    """Total and annualised return, volatility, Sharpe, max drawdown and beta, per ticker.

    risk_free is an annual rate supplied by the caller (Macro owns the rate). The default 0
    is stated on every Sharpe row. Each ticker uses its own trading days; beta uses the
    days it shares with the benchmark.
    """
    names = [tickers] if isinstance(tickers, str) else list(tickers)
    begin, stop = d.window_bounds(window, start, end, as_of, snapshot)
    rows: list[dict] = []
    for name in names:
        wide = d.closes([name], begin, stop, snapshot)
        close = wide[name]
        ret = close.pct_change().dropna()
        first, last = close.index[0], close.index[-1]
        per_year = d.periods_per_year([name])
        years = (last - first).days / 365.25
        total = close.iloc[-1] / close.iloc[0] - 1
        cagr = (1 + total) ** (1 / years) - 1 if years > 0 else np.nan
        vol = ret.std(ddof=1) * np.sqrt(per_year)
        sharpe = (ret.mean() * per_year - risk_free) / vol if vol > 0 else np.nan
        drawdown = (close / close.cummax() - 1).min()
        n = len(ret)
        common = dict(window=window if not start else "custom")
        rows += [
            d.row("stat", name, "total_return", total, d.pct(total), first, last, n, snapshot, **common),
            d.row("stat", name, "annualized_return", cagr, d.pct(cagr), first, last, n, snapshot, method="geometric (CAGR)", **common),
            d.row("stat", name, "annualized_volatility", vol, d.pct(vol), first, last, n, snapshot, periods_per_year=per_year, **common),
            d.row(
                "stat", name, "sharpe", sharpe, d.num(sharpe), first, last, n, snapshot,
                risk_free=risk_free, risk_free_display=d.pct(risk_free), periods_per_year=per_year,
                method="(mean daily return x periods - risk_free) / annualised vol", **common,
            ),
            d.row("stat", name, "max_drawdown", drawdown, d.pct(drawdown), first, last, n, snapshot, **common),
        ]
        if benchmark and benchmark != name:
            pair = d.returns([name, benchmark], begin, stop, snapshot)
            cov = np.cov(pair[name], pair[benchmark], ddof=1)
            beta = cov[0, 1] / cov[1, 1]
            rows.append(
                d.row("stat", name, "beta", beta, d.num(beta), pair.index[0], pair.index[-1], len(pair), snapshot,
                      benchmark=benchmark, **common)
            )
    return rows


def correlation(tickers, window: str = "1y", start=None, end=None, as_of=None, snapshot=None) -> list[dict]:
    """Pairwise correlation of daily returns on common trading days."""
    names = list(dict.fromkeys([tickers] if isinstance(tickers, str) else tickers))
    if len(names) < 2:
        raise ValueError("correlation needs at least two tickers")
    begin, stop = d.window_bounds(window, start, end, as_of, snapshot)
    ret = d.returns(names, begin, stop, snapshot)
    matrix = ret.corr()
    rows = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            value = float(matrix.loc[a, b])
            rows.append(
                d.row("correlation", f"{a}/{b}", "correlation", value, d.num(value), ret.index[0], ret.index[-1],
                      len(ret), snapshot, pair=[a, b])
            )
    return rows
