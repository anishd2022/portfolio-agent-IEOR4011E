"""Portfolio risk: volatility, historical and Monte Carlo VaR/CVaR, risk contribution."""

from __future__ import annotations

import numpy as np
import pandas as pd

from agent.quant.tools import _data as d

DEFAULT_SEED = 7
DEFAULT_SIMS = 10_000


def historical_var(port: pd.Series, confidence: float, horizon: int) -> tuple[float, float, int]:
    """Loss quantile and tail mean of overlapping `horizon`-day compounded portfolio returns."""
    if horizon > 1:
        port = np.expm1(np.log1p(port).rolling(horizon).sum()).dropna()
    cutoff = np.quantile(port, 1 - confidence)
    var = -cutoff
    cvar = -port[port <= cutoff].mean()
    return float(var), float(cvar), int(len(port))


def monte_carlo_var(ret: pd.DataFrame, weights: np.ndarray, confidence: float, horizon: int, sims: int, seed: int):
    """Multivariate-normal draws from the sample mean and covariance of daily returns,
    compounded over the horizon with daily rebalancing. Normal draws understate fat tails;
    compare with the historical number rather than treating either as a check on the other."""
    rng = np.random.default_rng(seed)
    mean = ret.mean().to_numpy()
    cov = ret.cov().to_numpy()
    draws = rng.multivariate_normal(mean, cov, size=(sims, horizon))
    port = np.prod(1 + draws @ weights, axis=1) - 1
    cutoff = np.quantile(port, 1 - confidence)
    return float(-cutoff), float(-port[port <= cutoff].mean())


def portfolio_risk(
    weights: dict,
    window: str = "5y",
    start: str | None = None,
    end: str | None = None,
    confidence: float = 0.95,
    horizon_days: int = 1,
    method: str = "both",
    notional: float | None = None,
    seed: int = DEFAULT_SEED,
    sims: int = DEFAULT_SIMS,
    as_of=None,
    snapshot=None,
) -> list[dict]:
    w = d.check_weights(weights)
    if not 0.5 < confidence < 1:
        raise ValueError("confidence must be between 0.5 and 1, e.g. 0.95")
    horizon = int(horizon_days)
    if not 1 <= horizon <= 63:
        raise ValueError("horizon_days must be between 1 and 63")
    method = (method or "both").lower()
    if method not in {"historical", "monte_carlo", "both"}:
        raise ValueError("method is historical, monte_carlo, or both")

    names = list(w)
    vector = np.array([w[name] for name in names])
    begin, stop = d.window_bounds(window, start, end, as_of, snapshot)
    ret = d.returns(names, begin, stop, snapshot)
    port = ret @ vector
    per_year = d.periods_per_year(names)
    first, last, n = ret.index[0], ret.index[-1], len(ret)

    cov = ret.cov().to_numpy()
    sigma = float(np.sqrt(vector @ cov @ vector))
    vol = sigma * np.sqrt(per_year)
    ann_ret = float(port.mean() * per_year)

    tag = "PORTFOLIO"
    shared = dict(
        weights=w, weights_display=d.weights_display(w), confidence=confidence,
        confidence_display=d.pct(confidence, 0), horizon_days=horizon,
        window=window if not start else "custom", rebalancing="daily",
    )
    rows = [
        d.row("risk", tag, "annualized_volatility", vol, d.pct(vol), first, last, n, snapshot, **shared),
        d.row("risk", tag, "annualized_mean_return", ann_ret, d.pct(ann_ret), first, last, n, snapshot,
              method="arithmetic mean x periods", **shared),
    ]

    def money(value):
        if notional is None:
            return {}
        return {"notional": float(notional), "loss_amount": float(value * notional), "loss_display": f"${value * notional:,.0f}"}

    if method in {"historical", "both"}:
        var, cvar, used = historical_var(port, confidence, horizon)
        rows += [
            d.row("risk", tag, "var", var, d.pct(var), first, last, n, snapshot, method="historical",
                  scenarios=used, **shared, **money(var)),
            d.row("risk", tag, "cvar", cvar, d.pct(cvar), first, last, n, snapshot, method="historical",
                  scenarios=used, **shared, **money(cvar)),
        ]
    if method in {"monte_carlo", "both"}:
        var, cvar = monte_carlo_var(ret, vector, confidence, horizon, int(sims), int(seed))
        rows += [
            d.row("risk", tag, "var", var, d.pct(var), first, last, n, snapshot, method="monte_carlo",
                  sims=int(sims), seed=int(seed), distribution="multivariate normal", **shared, **money(var)),
            d.row("risk", tag, "cvar", cvar, d.pct(cvar), first, last, n, snapshot, method="monte_carlo",
                  sims=int(sims), seed=int(seed), distribution="multivariate normal", **shared, **money(cvar)),
        ]

    # Share of portfolio variance from each position: w_i (Cov w)_i / w' Cov w
    marginal = cov @ vector
    for name, weight, m in zip(names, vector, marginal):
        share = float(weight * m / sigma**2) if sigma > 0 else np.nan
        rows.append(
            d.row("risk", name, "risk_contribution", share, d.pct(share), first, last, n, snapshot,
                  weight=float(weight), weight_display=d.pct(float(weight), 0), **shared)
        )
    return rows


MAX_GRID = 21


def portfolio_risk_grid(
    weight_sets: list,
    window: str = "5y",
    start: str | None = None,
    end: str | None = None,
    confidence: float = 0.95,
    horizon_days: int = 1,
    method: str = "both",
    notional: float | None = None,
    seed: int = DEFAULT_SEED,
    sims: int = DEFAULT_SIMS,
    as_of=None,
    snapshot=None,
) -> list[dict]:
    """Run portfolio_risk once per weight mix in a single tool call.

    Use this when the question asks for a grid (for example KO from 0% to 100% in
    10% steps with SPY = 1 − KO). One call stays inside the tool-loop limit; eleven
    separate portfolio_risk calls do not.
    """
    if not isinstance(weight_sets, list) or not weight_sets:
        raise ValueError("weight_sets is a non-empty list of {ticker: weight} objects")
    if len(weight_sets) > MAX_GRID:
        raise ValueError(f"at most {MAX_GRID} weight sets per call; got {len(weight_sets)}")

    rows: list[dict] = []
    vols: list[tuple[float, dict, str, str]] = []
    for weights in weight_sets:
        batch = portfolio_risk(
            weights, window, start, end, confidence, horizon_days, method, notional,
            seed=seed, sims=sims, as_of=as_of, snapshot=snapshot,
        )
        rows.extend(batch)
        vol = next(
            r for r in batch
            if r.get("ticker") == "PORTFOLIO" and r.get("metric") == "annualized_volatility"
        )
        vols.append((float(vol["value"]), vol["weights"], vol["weights_display"], vol["display"]))

    best_value, best_weights, best_display, best_vol = min(vols, key=lambda item: item[0])
    first = rows[0]["start"]
    last = rows[0]["end"]
    n = rows[0]["n_obs"]
    rows.append(
        d.row(
            "risk",
            "PORTFOLIO",
            "lowest_vol_mix",
            best_value,
            best_vol,
            first,
            last,
            n,
            snapshot,
            weights=best_weights,
            weights_display=best_display,
            n_mixes=len(weight_sets),
            window=window if not start else "custom",
            confidence=confidence,
            confidence_display=d.pct(confidence, 0),
            horizon_days=int(horizon_days),
            rebalancing="daily",
        )
    )
    return rows
