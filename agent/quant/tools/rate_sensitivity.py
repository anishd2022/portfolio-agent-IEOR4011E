"""Historical equity sensitivity to a point-in-time Treasury-yield change.

This is an observational weekly regression, not a causal model or forecast.
It reports a univariate estimate and a broad-market-controlled estimate when
SPY data is available, with Newey-West HAC uncertainty for both. The Quant
calculation reads the frozen Macro snapshot; it never calls the Macro agent or
a live data source.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from agent.macro.tools import _data as macro_data
from agent.quant.tools import _data as d

MIN_WEEKLY_OBS = 104
HAC_LAGS = 4  # four weekly lags (approximately one month)


def rate_sensitivity(
    tickers: list[str] | tuple[str, ...],
    shock_bps: float,
    window: str = "5y",
    start: str | None = None,
    end: str | None = None,
    weights: dict[str, float] | None = None,
    *,
    as_of=None,
    snapshot: Path | str | None = None,
    macro_snapshot: Path | str | None = None,
) -> list[dict]:
    """Estimate weekly return response per 100bp change in DGS10.

    FRED DGS10 is measured in percentage points, so a 100bp shock is one unit
    of the regression input. The result includes univariate OLS and, when SPY
    is available, a market-controlled OLS estimate. Both use Newey-West HAC
    standard errors. These are historical associations, not causal effects or
    forecasts. If weights are supplied, positions must sum to one.
    """
    names = list(dict.fromkeys(str(t).strip() for t in tickers))
    if not names:
        raise ValueError("at least one security ticker is required")
    shock_bps = float(shock_bps)
    if not np.isfinite(shock_bps):
        raise ValueError("shock_bps must be finite")
    if weights is not None:
        clean_weights = d.check_weights(weights)
        if set(clean_weights) != set(names):
            raise ValueError("weights must match the requested ticker list")
    else:
        clean_weights = None

    begin, stop = d.window_bounds(window, start, end, as_of, snapshot)
    stop = min(stop, macro_data.cutoff(as_of, macro_snapshot))
    if begin >= stop:
        return [_unavailable(names, begin, begin, 0, snapshot, macro_snapshot,
                             "No overlapping Quant and Macro snapshot dates in this window.")]

    prices = d.prices(snapshot)
    known = set(prices["ticker"].astype(str).unique())
    missing = [name for name in names if name not in known]
    if missing:
        raise ValueError(f"no prices in the snapshot for: {', '.join(missing)}")

    try:
        rate = macro_data.series_frame("DGS10", as_of, macro_snapshot)
    except (FileNotFoundError, ValueError) as error:
        return [_unavailable(names, begin, stop, 0, snapshot, macro_snapshot,
                             f"Point-in-time DGS10 data unavailable: {error}")]

    rate = rate.loc[(rate["date"] >= begin) & (rate["date"] <= stop)].copy()
    if rate.empty:
        return [_unavailable(names, begin, stop, 0, snapshot, macro_snapshot,
                             "No point-in-time DGS10 observations in this window.")]
    rate_weekly = rate.set_index("date")["value"].resample("W-FRI").last().dropna()

    weekly_returns: dict[str, pd.Series] = {}
    for ticker in names:
        selected = prices.loc[
            (prices["ticker"] == ticker)
            & (prices["date"] >= begin)
            & (prices["date"] <= stop), ["date", "close"]
        ].set_index("date")["close"].sort_index()
        weekly_close = selected.resample("W-FRI").last().dropna()
        weekly_returns[ticker] = weekly_close.pct_change().rename(ticker)

    has_market_control = "SPY" in known and "SPY" not in names
    if has_market_control:
        selected = prices.loc[
            (prices["ticker"] == "SPY")
            & (prices["date"] >= begin)
            & (prices["date"] <= stop), ["date", "close"]
        ].set_index("date")["close"].sort_index()
        market_weekly = selected.resample("W-FRI").last().dropna()
        weekly_returns["__SPY_MARKET_CONTROL__"] = market_weekly.pct_change().rename(
            "SPY_market_return"
        )

    panel = pd.concat([rate_weekly.rename("DGS10"), *weekly_returns.values()], axis=1).dropna()
    panel = panel.loc[(panel.index >= begin) & (panel.index <= stop)]
    x = panel["DGS10"].diff().dropna()
    response = panel.loc[x.index]
    if len(x) < MIN_WEEKLY_OBS:
        return [_unavailable(
            names, begin, stop, len(x), snapshot, macro_snapshot,
            f"Need at least {MIN_WEEKLY_OBS} aligned weekly return/rate-change observations; found {len(x)}.",
        )]
    X = np.column_stack([np.ones(len(x)), x.to_numpy(dtype=float)])
    x_values = x.to_numpy(dtype=float)
    if float(np.var(x_values, ddof=1)) <= 1e-12:
        return [_unavailable(names, begin, stop, len(x), snapshot, macro_snapshot,
                             "DGS10 did not vary enough to estimate a sensitivity.")]

    macro_first = rate.loc[rate["date"] <= response.index[0]].tail(1)
    macro_last = rate.loc[rate["date"] <= response.index[-1]].tail(1)
    points = []
    if not macro_first.empty:
        points.append(macro_data.citation_point(macro_first.iloc[0], "DGS10"))
    if not macro_last.empty and (macro_first.empty or macro_last.iloc[0]["date"] != macro_first.iloc[0]["date"]):
        points.append(macro_data.citation_point(macro_last.iloc[0], "DGS10"))

    rows, betas, residuals = [], [], []
    shock_pp = shock_bps / 100.0
    for ticker in names:
        y = response[ticker].to_numpy(dtype=float)
        coefficients, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
        if rank < 2:
            return [_unavailable(names, begin, stop, len(x), snapshot, macro_snapshot,
                                 "The regression design is singular; sensitivity was not estimated.")]
        fitted = X @ coefficients
        residual = y - fitted
        sse = float(residual @ residual)
        dof = len(y) - 2
        if dof <= 0:
            return [_unavailable(names, begin, stop, len(x), snapshot, macro_snapshot,
                                 "Too few observations to estimate regression uncertainty.")]
        covariance = (sse / dof) * np.linalg.inv(X.T @ X)
        beta = float(coefficients[1])
        betas.append(beta)
        residuals.append(residual)
        beta_se_classic = float(np.sqrt(max(covariance[1, 1], 0.0)))
        beta_se = _hac_standard_error(X, residual, 1)
        impact = beta * shock_pp
        ci_low, ci_high = _impact_interval(impact, beta_se, shock_pp)
        centered = y - y.mean()
        r2 = 1.0 - sse / float(centered @ centered) if float(centered @ centered) > 0 else 0.0
        weight = clean_weights[ticker] if clean_weights else None

        market_fields = _market_adjusted_fields(
            response[ticker].to_numpy(dtype=float),
            x_values,
            response["SPY_market_return"].to_numpy(dtype=float) if has_market_control else None,
            shock_pp,
        )
        rows.append(d.row(
            "rate_sensitivity", ticker, "estimated_weekly_return_impact", impact, d.pct(impact),
            response.index[0], response.index[-1], len(y), snapshot,
            factor="DGS10", shock_bps=shock_bps, shock_display=f"{shock_bps:+g} bp",
            beta_per_100bp=beta, beta_display=f"{beta * 100:+.2f}% return per +100 bp",
            beta_standard_error=beta_se, beta_standard_error_display=d.pct(beta_se),
            beta_standard_error_classic=beta_se_classic,
            beta_standard_error_classic_display=d.pct(beta_se_classic),
            standard_error_method=f"Newey-West HAC with {HAC_LAGS} weekly lags",
            impact_ci_95=[ci_low, ci_high], impact_ci_95_display=[d.pct(ci_low), d.pct(ci_high)],
            r2=float(r2), r2_display=d.num(float(r2)), weak_fit=bool(r2 < 0.1),
            max_observed_weekly_change_bps=float(np.max(np.abs(x_values)) * 100),
            extrapolates_beyond_observed=bool(abs(shock_bps) > np.max(np.abs(x_values)) * 100),
            **market_fields,
            weight=weight,
            method=("univariate weekly OLS with intercept; Newey-West HAC uncertainty"),
            interpretation="historical association; not causal and not a forecast",
            series="DGS10", macro_snapshot=macro_data.snapshot_id(macro_snapshot),
            citation_points=points,
        ))

    if clean_weights is not None:
        weights_vector = np.array([clean_weights[ticker] for ticker in names], dtype=float)
        residual_matrix = np.column_stack(residuals)
        portfolio_beta = float(weights_vector @ np.asarray(betas))
        portfolio_residual = residual_matrix @ weights_vector
        portfolio_beta_se = _hac_standard_error(X, portfolio_residual, 1)
        portfolio_impact = portfolio_beta * shock_pp
        portfolio_ci = _impact_interval(portfolio_impact, portfolio_beta_se, shock_pp)
        portfolio_market_fields = _market_adjusted_fields(
            response[names].to_numpy(dtype=float) @ weights_vector,
            x_values,
            response["SPY_market_return"].to_numpy(dtype=float) if has_market_control else None,
            shock_pp,
        )
        rows.append(d.row(
            "rate_sensitivity", "PORTFOLIO", "estimated_weekly_return_impact", portfolio_impact,
            d.pct(portfolio_impact), response.index[0], response.index[-1], len(x), snapshot,
            factor="DGS10", shock_bps=shock_bps, shock_display=f"{shock_bps:+g} bp",
            beta_per_100bp=portfolio_beta,
            beta_display=f"{portfolio_beta * 100:+.2f}% portfolio return per +100 bp",
            impact_ci_95=portfolio_ci,
            impact_ci_95_display=[d.pct(portfolio_ci[0]), d.pct(portfolio_ci[1])],
            beta_standard_error=portfolio_beta_se,
            beta_standard_error_display=d.pct(portfolio_beta_se),
            standard_error_method=f"Newey-West HAC with {HAC_LAGS} weekly lags",
            r2=None, r2_display=None,
            weights=clean_weights, weights_display=d.weights_display(clean_weights),
            **portfolio_market_fields,
            method="weighted portfolio return regression; Newey-West HAC uncertainty",
            interpretation="historical association; not causal and not a forecast",
            series="DGS10", macro_snapshot=macro_data.snapshot_id(macro_snapshot),
            citation_points=points,
        ))
    return rows


def _hac_standard_error(design: np.ndarray, residual: np.ndarray, coefficient: int) -> float:
    """Newey-West/Bartlett HAC standard error for one regression coefficient."""
    x = np.asarray(design, dtype=float)
    u = np.asarray(residual, dtype=float)
    n = len(u)
    bread = np.linalg.inv(x.T @ x)
    scores = x * u[:, None]
    meat = scores.T @ scores
    lags = min(HAC_LAGS, n - 1)
    for lag in range(1, lags + 1):
        weight = 1.0 - lag / (lags + 1.0)
        cross = scores[lag:].T @ scores[:-lag]
        meat += weight * (cross + cross.T)
    covariance = bread @ meat @ bread
    return float(np.sqrt(max(covariance[coefficient, coefficient], 0.0)))


def _impact_interval(impact: float, beta_se: float, shock_pp: float) -> list[float]:
    return sorted((
        impact - 1.96 * beta_se * shock_pp,
        impact + 1.96 * beta_se * shock_pp,
    ))


def _market_adjusted_fields(
    y: np.ndarray,
    rate_change: np.ndarray,
    market_return: np.ndarray | None,
    shock_pp: float,
) -> dict:
    """Fit a second OLS model controlling for SPY's weekly market return."""
    if market_return is None:
        return {
            "market_adjusted_available": False,
            "market_adjusted_reason": "SPY is unavailable or is itself one of the requested securities.",
            "market_adjusted_beta_per_100bp": None,
            "market_adjusted_impact": None,
            "market_adjusted_impact_display": None,
            "market_adjusted_standard_error": None,
            "market_adjusted_impact_ci_95": None,
            "market_adjusted_r2": None,
            "control_tickers": [],
        }

    y = np.asarray(y, dtype=float)
    rate_change = np.asarray(rate_change, dtype=float)
    market_return = np.asarray(market_return, dtype=float)
    if not (len(y) == len(rate_change) == len(market_return)):
        return {
            "market_adjusted_available": False,
            "market_adjusted_reason": "Insufficient aligned SPY observations for a controlled estimate.",
            "market_adjusted_beta_per_100bp": None,
            "market_adjusted_impact": None,
            "market_adjusted_impact_display": None,
            "market_adjusted_standard_error": None,
            "market_adjusted_impact_ci_95": None,
            "market_adjusted_r2": None,
            "control_tickers": [],
        }
    design = np.column_stack([np.ones(len(y)), rate_change, market_return])
    coefficients, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    if rank < design.shape[1] or len(y) <= design.shape[1]:
        return {
            "market_adjusted_available": False,
            "market_adjusted_reason": "The SPY-controlled regression is singular or has too few observations.",
            "market_adjusted_beta_per_100bp": None,
            "market_adjusted_impact": None,
            "market_adjusted_impact_display": None,
            "market_adjusted_standard_error": None,
            "market_adjusted_impact_ci_95": None,
            "market_adjusted_r2": None,
            "control_tickers": [],
        }
    residual = y - design @ coefficients
    beta = float(coefficients[1])
    beta_se = _hac_standard_error(design, residual, 1)
    impact = beta * shock_pp
    centered = y - y.mean()
    sst = float(centered @ centered)
    r2 = 1.0 - float(residual @ residual) / sst if sst > 0 else 0.0
    interval = _impact_interval(impact, beta_se, shock_pp)
    return {
        "market_adjusted_available": True,
        "market_adjusted_reason": None,
        "market_adjusted_beta_per_100bp": beta,
        "market_adjusted_beta_display": f"{beta * 100:+.2f}% return per +100 bp, controlling for SPY",
        "market_adjusted_impact": impact,
        "market_adjusted_impact_display": d.pct(impact),
        "market_adjusted_standard_error": beta_se,
        "market_adjusted_standard_error_display": d.pct(beta_se),
        "market_adjusted_impact_ci_95": interval,
        "market_adjusted_impact_ci_95_display": [d.pct(value) for value in interval],
        "market_adjusted_r2": r2,
        "market_adjusted_r2_display": d.num(r2),
        "control_tickers": ["SPY"],
    }


def _unavailable(names, begin, stop, n_obs, snapshot, macro_snapshot, reason) -> dict:
    return d.row(
        "rate_sensitivity", names[0] if len(names) == 1 else "PORTFOLIO",
        "estimated_weekly_return_impact", None, None, begin, stop, n_obs, snapshot,
        factor="DGS10", series="DGS10", macro_snapshot=macro_data.snapshot_id(macro_snapshot),
        reason=reason, interpretation="No sensitivity estimate was produced.",
    )
