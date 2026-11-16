"""Stress tests on prices only: replay a historical window, or shock a market factor.

A rate shock needs a rate series, which Macro owns. Quant does not read FRED. The
model reports a macro_series gap; the coordinator can pass Quant a priced factor
(TLT or IEF) or a series from Macro.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from agent.quant.tools import _data as d

SCENARIOS = {
    "gfc_2008": ("2008-09-12", "2009-03-09", "Lehman to the March 2009 low"),
    "euro_crisis_2011": ("2011-07-22", "2011-10-03", "US downgrade and euro debt crisis"),
    "taper_tantrum_2013": ("2013-05-21", "2013-06-24", "Fed taper signal"),
    "oil_crash_2014": ("2014-06-20", "2016-02-11", "2014-16 oil price collapse"),
    "covid_2020": ("2020-02-19", "2020-03-23", "Covid crash, peak to trough"),
    "rates_2022": ("2021-12-31", "2022-12-30", "2022 hiking cycle, calendar year"),
}


def stress_test(
    weights: dict,
    scenario: str,
    factor: str | None = None,
    shock: float | None = None,
    start: str | None = None,
    end: str | None = None,
    window: str = "5y",
    as_of=None,
    snapshot=None,
) -> list[dict]:
    """scenario: a name in SCENARIOS, "custom" (with start and end), or "factor" (with factor and shock).

    Historical: each position's actual return over the window, buy-and-hold, combined
    at today's weights. Factor: each position's beta to the factor's daily returns over
    `window`, times the shock. R squared is returned so a weak fit can be stated.
    """
    w = d.check_weights(weights)
    names = list(w)
    name = (scenario or "").strip().lower()
    if name == "factor":
        return _factor(w, names, factor, shock, window, start, end, as_of, snapshot)

    if name == "custom":
        if not (start and end):
            raise ValueError("a custom scenario needs start and end dates")
        begin, stop, label = pd.Timestamp(start), pd.Timestamp(end), "custom window"
    elif name in SCENARIOS:
        a, b, label = SCENARIOS[name]
        begin, stop = pd.Timestamp(a), pd.Timestamp(b)
    else:
        raise ValueError(f"unknown scenario: {scenario}. Use factor, custom, or one of {', '.join(SCENARIOS)}")
    if stop > d.end_date(as_of, snapshot):
        raise ValueError("the scenario ends after as_of")

    d.fill_gaps(names, begin, stop, snapshot)
    frame = d.prices(snapshot)
    rows, total = [], 0.0
    short = []
    for ticker in names:
        series = frame.loc[(frame["ticker"] == ticker) & (frame["date"] >= begin) & (frame["date"] <= stop)]
        history = frame.loc[frame["ticker"] == ticker, "date"]
        if series.empty or history.min() > begin + pd.Timedelta(days=5):
            short.append(ticker)
            continue
        d.check_positive(series.set_index("date")[["close"]].rename(columns={"close": ticker}))
        move = float(series["close"].iloc[-1] / series["close"].iloc[0] - 1)
        total += w[ticker] * move
        rows.append(
            d.row("stress", ticker, "scenario_return", move, d.pct(move), series["date"].iloc[0], series["date"].iloc[-1],
                  len(series), snapshot, scenario=name, scenario_label=label, weight=w[ticker],
                  contribution=w[ticker] * move, contribution_display=d.pct(w[ticker] * move))
        )
    if short:
        raise ValueError(f"no price history over {name} ({begin.date()} to {stop.date()}) for: {', '.join(short)}")
    rows.append(
        d.row("stress", "PORTFOLIO", "scenario_return", total, d.pct(total), begin, stop,
              max(r["n_obs"] for r in rows), snapshot, scenario=name,
              scenario_label=label, weights=w, weights_display=d.weights_display(w), method="buy and hold over the window")
    )
    return rows


def _factor(w, names, factor, shock, window, start, end, as_of, snapshot) -> list[dict]:
    if not factor or shock is None:
        raise ValueError("a factor scenario needs factor (a ticker such as SPY, TLT, USO) and shock (e.g. -0.2)")
    shock = float(shock)
    begin, stop = d.window_bounds(window, start, end, as_of, snapshot)
    columns = list(dict.fromkeys(names + [factor]))
    ret = d.returns(columns, begin, stop, snapshot)
    x = ret[factor].to_numpy()
    rows, total = [], 0.0
    for ticker in names:
        y = ret[ticker].to_numpy()
        beta, alpha = np.polyfit(x, y, 1)
        fitted = alpha + beta * x
        r2 = 1 - np.sum((y - fitted) ** 2) / np.sum((y - y.mean()) ** 2)
        impact = beta * shock
        total += w[ticker] * impact
        rows.append(
            d.row("stress", ticker, "factor_impact", impact, d.pct(impact), ret.index[0], ret.index[-1], len(ret),
                  snapshot, scenario="factor", factor=factor, shock=shock, shock_display=d.pct(shock, 0),
                  beta=float(beta), beta_display=d.num(float(beta)), r2=float(r2), r2_display=d.num(float(r2)),
                  weak_fit=bool(r2 < 0.3), weight=w[ticker])
        )
    rows.append(
        d.row("stress", "PORTFOLIO", "factor_impact", total, d.pct(total), ret.index[0], ret.index[-1], len(ret),
              snapshot, scenario="factor", factor=factor, shock=shock, shock_display=d.pct(shock, 0),
              weights=w, weights_display=d.weights_display(w), method="sum of weight x beta x shock (linear, one day)")
    )
    return rows
