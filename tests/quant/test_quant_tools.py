"""Every Quant number against an independent NumPy/pandas recomputation.

The expected values below are computed from the raw fixture closes in this file.
They do not import agent.quant.tools._data or any other tool helper, so a bug in
the tool math cannot pass as verified.
"""

import numpy as np
import pandas as pd
import pytest

from agent.quant.tools.market import correlation, get_price, return_stats
from agent.quant.tools.multiples import compute_multiple
from agent.quant.tools.portfolio import portfolio_risk, portfolio_risk_grid
from agent.quant.tools.stress import stress_test
from agent.quant.tools.rate_sensitivity import MIN_WEEKLY_OBS, rate_sensitivity

AS_OF = "2024-12-31"
START, END = pd.Timestamp("2023-12-31"), pd.Timestamp("2024-12-31")  # the "1y" window at AS_OF


def _one(rows, metric, ticker=None, method=None):
    hits = [r for r in rows if r["metric"] == metric and (ticker is None or r["ticker"] == ticker)
            and (method is None or r.get("method") == method)]
    assert len(hits) == 1, (metric, ticker, method, hits)
    return hits[0]


def _window(wide, names, start=START, end=END):
    return wide.loc[(wide.index >= start) & (wide.index <= end), names].dropna()


# ---------- prices and as_of


def test_price_is_the_last_close_on_or_before_as_of_and_never_after(snapshot, wide):
    row = get_price("AAA", as_of=AS_OF, snapshot=snapshot)[0]
    expected = wide["AAA"].loc[:AS_OF].dropna()
    assert row["value"] == pytest.approx(expected.iloc[-1])
    assert row["end"] == str(expected.index[-1].date())
    assert row["display"] == f"{expected.iloc[-1]:,.2f}"
    assert pd.Timestamp(row["end"]) <= pd.Timestamp(AS_OF)


def test_unknown_ticker_is_an_error_not_a_number(snapshot):
    with pytest.raises(ValueError, match="no prices"):
        get_price("ZZZ", as_of=AS_OF, snapshot=snapshot)


# ---------- return statistics


def test_return_stats_match_numpy(snapshot, wide):
    rows = return_stats(["AAA"], "1y", as_of=AS_OF, snapshot=snapshot)
    close = _window(wide, ["AAA"])["AAA"]
    ret = close.pct_change().dropna().to_numpy()
    years = (close.index[-1] - close.index[0]).days / 365.25
    total = close.iloc[-1] / close.iloc[0] - 1
    assert _one(rows, "total_return")["value"] == pytest.approx(total)
    assert _one(rows, "annualized_return")["value"] == pytest.approx((1 + total) ** (1 / years) - 1)
    vol = ret.std(ddof=1) * np.sqrt(252)
    assert _one(rows, "annualized_volatility")["value"] == pytest.approx(vol)
    assert _one(rows, "sharpe")["value"] == pytest.approx(ret.mean() * 252 / vol)
    peak = np.maximum.accumulate(close.to_numpy())
    assert _one(rows, "max_drawdown")["value"] == pytest.approx((close.to_numpy() / peak - 1).min())

    pair = _window(wide, ["AAA", "SPY"]).pct_change().dropna()
    x, y = pair["SPY"].to_numpy(), pair["AAA"].to_numpy()
    beta = np.sum((x - x.mean()) * (y - y.mean())) / np.sum((x - x.mean()) ** 2)
    assert _one(rows, "beta")["value"] == pytest.approx(beta)


def test_sharpe_uses_the_supplied_risk_free_rate(snapshot):
    zero = _one(return_stats(["AAA"], "1y", as_of=AS_OF, snapshot=snapshot), "sharpe")
    four = _one(return_stats(["AAA"], "1y", risk_free=0.04, as_of=AS_OF, snapshot=snapshot), "sharpe")
    vol = _one(return_stats(["AAA"], "1y", as_of=AS_OF, snapshot=snapshot), "annualized_volatility")["value"]
    assert zero["value"] - four["value"] == pytest.approx(0.04 / vol)
    assert four["risk_free_display"] == "4.00%"


def test_mixed_calendars_keep_monday_returns(snapshot, wide):
    # Weekend ALLDAY rows must not turn every SPY Monday return into a gap.
    rows = correlation(["SPY", "ALLDAY"], "1y", as_of=AS_OF, snapshot=snapshot)
    common = _window(wide, ["SPY", "ALLDAY"])
    ret = common.pct_change().dropna()
    assert rows[0]["n_obs"] == len(ret)
    assert (ret.index.day_of_week == 0).sum() > 45
    assert rows[0]["value"] == pytest.approx(np.corrcoef(ret["SPY"], ret["ALLDAY"])[0, 1])


# ---------- portfolio risk


def test_historical_var_and_cvar_match_numpy(snapshot, wide):
    w = {"AAA": 0.6, "BBB": 0.4}
    rows = portfolio_risk(w, "1y", method="historical", as_of=AS_OF, snapshot=snapshot)
    ret = _window(wide, ["AAA", "BBB"]).pct_change().dropna()
    port = 0.6 * ret["AAA"].to_numpy() + 0.4 * ret["BBB"].to_numpy()
    q = np.quantile(port, 0.05)
    assert _one(rows, "var", method="historical")["value"] == pytest.approx(-q)
    assert _one(rows, "cvar", method="historical")["value"] == pytest.approx(-port[port <= q].mean())
    assert _one(rows, "annualized_volatility", "PORTFOLIO")["value"] == pytest.approx(port.std(ddof=1) * np.sqrt(252))


def test_multi_day_historical_var_compounds_overlapping_windows(snapshot, wide):
    rows = portfolio_risk({"AAA": 0.5, "BBB": 0.5}, "1y", horizon_days=5, method="historical", as_of=AS_OF, snapshot=snapshot)
    ret = _window(wide, ["AAA", "BBB"]).pct_change().dropna()
    daily = 0.5 * ret["AAA"].to_numpy() + 0.5 * ret["BBB"].to_numpy()
    five = np.array([np.prod(1 + daily[i:i + 5]) - 1 for i in range(len(daily) - 4)])
    assert _one(rows, "var", method="historical")["value"] == pytest.approx(-np.quantile(five, 0.05))


def test_monte_carlo_var_is_reproducible_with_the_seed(snapshot, wide):
    w = {"AAA": 0.6, "BBB": 0.4}
    a = _one(portfolio_risk(w, "1y", method="monte_carlo", as_of=AS_OF, snapshot=snapshot), "var", method="monte_carlo")
    b = _one(portfolio_risk(w, "1y", method="monte_carlo", as_of=AS_OF, snapshot=snapshot), "var", method="monte_carlo")
    assert a["value"] == b["value"] and a["seed"] == 7 and a["sims"] == 10_000
    # Independent draw with the same seed and moments.
    ret = _window(wide, ["AAA", "BBB"]).pct_change().dropna()
    draws = np.random.default_rng(7).multivariate_normal(ret.mean().to_numpy(), ret.cov().to_numpy(), size=(10_000, 1))
    port = np.prod(1 + draws @ np.array([0.6, 0.4]), axis=1) - 1
    assert a["value"] == pytest.approx(-np.quantile(port, 0.05))


def test_risk_contributions_add_up_to_one(snapshot):
    rows = portfolio_risk({"AAA": 0.5, "BBB": 0.3, "SPY": 0.2}, "1y", as_of=AS_OF, snapshot=snapshot)
    shares = [r["value"] for r in rows if r["metric"] == "risk_contribution"]
    assert sum(shares) == pytest.approx(1.0)


def test_notional_gives_a_dollar_loss(snapshot):
    var = _one(portfolio_risk({"AAA": 1.0}, "1y", method="historical", notional=1_000_000, as_of=AS_OF,
                              snapshot=snapshot), "var", method="historical")
    assert var["loss_amount"] == pytest.approx(var["value"] * 1_000_000)
    assert var["loss_display"].startswith("$")


def test_portfolio_risk_grid_covers_every_mix_and_marks_lowest_vol(snapshot):
    sets = [{"AAA": w, "BBB": 1 - w} for w in (0.0, 0.3, 0.6, 1.0)]
    rows = portfolio_risk_grid(sets, "1y", method="historical", notional=50_000, as_of=AS_OF, snapshot=snapshot)
    mixes = {r["weights_display"] for r in rows if r["metric"] == "annualized_volatility" and r["ticker"] == "PORTFOLIO"}
    assert mixes == {"AAA 0%, BBB 100%", "AAA 30%, BBB 70%", "AAA 60%, BBB 40%", "AAA 100%, BBB 0%"}
    best = _one(rows, "lowest_vol_mix", "PORTFOLIO")
    vols = [
        r for r in rows
        if r["metric"] == "annualized_volatility" and r["ticker"] == "PORTFOLIO"
    ]
    assert best["value"] == min(r["value"] for r in vols)
    assert best["n_mixes"] == 4


def test_portfolio_risk_grid_refuses_an_empty_or_oversized_list(snapshot):
    with pytest.raises(ValueError, match="weight_sets"):
        portfolio_risk_grid([], "1y", as_of=AS_OF, snapshot=snapshot)
    with pytest.raises(ValueError, match="at most 21"):
        portfolio_risk_grid([{"AAA": 1.0}] * 22, "1y", as_of=AS_OF, snapshot=snapshot)


@pytest.mark.parametrize("weights", [{}, None, {"AAA": 0.6, "BBB": 0.3}])
def test_missing_or_bad_weights_are_refused(snapshot, weights):
    with pytest.raises(ValueError, match="weights"):
        portfolio_risk(weights, "1y", as_of=AS_OF, snapshot=snapshot)


# ---------- stress tests


def test_custom_replay_is_buy_and_hold_at_the_weights(snapshot, wide):
    rows = stress_test({"AAA": 0.7, "BBB": 0.3}, "custom", start="2022-01-03", end="2022-06-30", as_of=AS_OF,
                       snapshot=snapshot)
    move = lambda t: wide[t].loc["2022-01-03":"2022-06-30"].iloc[-1] / wide[t].loc["2022-01-03":"2022-06-30"].iloc[0] - 1
    assert _one(rows, "scenario_return", "AAA")["value"] == pytest.approx(move("AAA"))
    assert _one(rows, "scenario_return", "PORTFOLIO")["value"] == pytest.approx(0.7 * move("AAA") + 0.3 * move("BBB"))


def test_factor_shock_is_weight_times_beta_times_shock(snapshot, wide):
    rows = stress_test({"AAA": 0.5, "BBB": 0.5}, "factor", factor="SPY", shock=-0.2, window="1y", as_of=AS_OF,
                       snapshot=snapshot)
    ret = _window(wide, ["AAA", "BBB", "SPY"]).pct_change().dropna()
    X = np.column_stack([np.ones(len(ret)), ret["SPY"]])
    betas = {t: np.linalg.lstsq(X, ret[t].to_numpy(), rcond=None)[0][1] for t in ("AAA", "BBB")}
    assert _one(rows, "factor_impact", "AAA")["beta"] == pytest.approx(betas["AAA"])
    assert _one(rows, "factor_impact", "PORTFOLIO")["value"] == pytest.approx(-0.2 * 0.5 * (betas["AAA"] + betas["BBB"]))
    assert 0 <= _one(rows, "factor_impact", "BBB")["r2"] <= 1


def test_a_scenario_before_the_instrument_existed_is_refused(snapshot):
    with pytest.raises(ValueError, match="no price history"):
        stress_test({"AAA": 1.0}, "gfc_2008", as_of=AS_OF, snapshot=snapshot)


def test_a_scenario_after_as_of_is_refused(snapshot):
    with pytest.raises(ValueError, match="after as_of"):
        stress_test({"AAA": 1.0}, "custom", start="2025-01-02", end="2025-03-31", as_of=AS_OF, snapshot=snapshot)


def test_rate_sensitivity_recomputes_weekly_ols_and_cites_point_in_time_macro(
    snapshot, wide, rate_macro_snapshot
):
    rows = rate_sensitivity(["AAA"], 100, "5y", as_of=AS_OF, snapshot=snapshot,
                            macro_snapshot=rate_macro_snapshot)
    estimate = _one(rows, "estimated_weekly_return_impact", "AAA")

    # Independent construction from raw snapshots; no Quant or Macro tool helpers.
    prices = pd.read_parquet(snapshot / "prices.parquet")
    security = prices.loc[(prices.ticker == "AAA") & (prices.date >= "2019-12-31")
                          & (prices.date <= AS_OF)].set_index("date").close
    weekly_security = security.resample("W-FRI").last().dropna().pct_change().rename("AAA")
    macro = pd.read_parquet(rate_macro_snapshot / "observations.parquet")
    macro = macro.loc[(macro.series == "DGS10") & (macro.date >= "2019-12-31")
                      & (macro.date <= AS_OF) & (macro.realtime_start <= AS_OF)
                      & (macro.realtime_end >= AS_OF)]
    weekly_rate = macro.set_index("date").value.resample("W-FRI").last().dropna().rename("DGS10")
    pair = pd.concat([weekly_security, weekly_rate], axis=1).dropna()
    pair = pair.loc["2019-12-31":"2024-12-31"]
    pair["rate_change"] = pair["DGS10"].diff()
    pair = pair.dropna()
    X = np.column_stack([np.ones(len(pair)), pair.rate_change.to_numpy()])
    beta = np.linalg.lstsq(X, pair.AAA.to_numpy(), rcond=None)[0][1]
    expected_r2 = np.corrcoef(pair.AAA, pair.rate_change)[0, 1] ** 2

    assert estimate["n_obs"] >= MIN_WEEKLY_OBS
    assert estimate["beta_per_100bp"] == pytest.approx(beta)
    assert estimate["value"] == pytest.approx(beta)  # 100bp equals one percentage point
    assert estimate["r2"] == pytest.approx(expected_r2)
    assert estimate["factor"] == "DGS10"
    assert estimate["interpretation"] == "historical association; not causal and not a forecast"
    assert estimate["citation_points"]
    assert all(point["release_date"] <= AS_OF for point in estimate["citation_points"])
    assert estimate["macro_snapshot"].startswith("macro-snapshot@")
    assert estimate["market_adjusted_available"] is True
    assert estimate["control_tickers"] == ["SPY"]

    # Independently reconstruct the SPY-controlled coefficient from raw prices.
    spy = prices.loc[(prices.ticker == "SPY") & (prices.date >= "2019-12-31")
                     & (prices.date <= AS_OF)].set_index("date").close
    weekly_spy = spy.resample("W-FRI").last().dropna().pct_change().rename("SPY")
    controlled = pd.concat([weekly_security, weekly_spy, weekly_rate], axis=1).dropna()
    controlled = controlled.loc["2019-12-31":"2024-12-31"]
    controlled["rate_change"] = controlled["DGS10"].diff()
    controlled = controlled.dropna()
    X_control = np.column_stack([
        np.ones(len(controlled)), controlled["rate_change"], controlled["SPY"]
    ])
    y_control = controlled["AAA"].to_numpy()
    coef_control = np.linalg.lstsq(X_control, y_control, rcond=None)[0]
    residual_control = y_control - X_control @ coef_control
    assert estimate["market_adjusted_beta_per_100bp"] == pytest.approx(coef_control[1])
    assert estimate["market_adjusted_impact"] == pytest.approx(coef_control[1])
    assert 0 <= estimate["market_adjusted_r2"] <= 1
    assert len(estimate["market_adjusted_impact_ci_95"]) == 2
    assert estimate["standard_error_method"] == "Newey-West HAC with 4 weekly lags"


def test_rate_sensitivity_returns_a_clear_gap_when_history_is_too_short(snapshot, rate_macro_snapshot):
    row = rate_sensitivity(["AAA"], 100, "1m", as_of=AS_OF, snapshot=snapshot,
                           macro_snapshot=rate_macro_snapshot)[0]
    assert row["found"] is False
    assert "Need at least" in row["reason"]


def test_rate_sensitivity_portfolio_uses_only_supplied_weights(snapshot, rate_macro_snapshot):
    rows = rate_sensitivity(["AAA", "BBB"], 100, "5y", weights={"AAA": 0.7, "BBB": 0.3},
                            as_of=AS_OF, snapshot=snapshot, macro_snapshot=rate_macro_snapshot)
    estimate = _one(rows, "estimated_weekly_return_impact", "PORTFOLIO")
    a = _one(rows, "estimated_weekly_return_impact", "AAA")["value"]
    b = _one(rows, "estimated_weekly_return_impact", "BBB")["value"]
    assert estimate["value"] == pytest.approx(0.7 * a + 0.3 * b)
    assert len(estimate["impact_ci_95"]) == 2
    assert estimate["impact_ci_95"][0] <= estimate["value"] <= estimate["impact_ci_95"][1]
    assert estimate["market_adjusted_available"] is True


def test_rate_sensitivity_disables_market_control_when_spy_is_requested(snapshot, rate_macro_snapshot):
    row = _one(rate_sensitivity(["SPY"], 100, "5y", as_of=AS_OF,
                                snapshot=snapshot, macro_snapshot=rate_macro_snapshot),
               "estimated_weekly_return_impact", "SPY")
    assert row["market_adjusted_available"] is False
    assert "SPY is unavailable" in row["market_adjusted_reason"]


def test_rate_sensitivity_rejects_weights_that_do_not_sum_to_one(snapshot, rate_macro_snapshot):
    with pytest.raises(ValueError, match="sum to"):
        rate_sensitivity(["AAA", "BBB"], 100, "5y", weights={"AAA": 0.6, "BBB": 0.3},
                         as_of=AS_OF, snapshot=snapshot, macro_snapshot=rate_macro_snapshot)


# ---------- multiples


def test_pe_is_price_over_supplied_eps(snapshot, wide):
    rows = compute_multiple("AAA", "P/E", 4.0, as_of=AS_OF, snapshot=snapshot)
    assert _one(rows, "pe")["value"] == pytest.approx(wide["AAA"].loc[:AS_OF].dropna().iloc[-1] / 4.0)


def test_pe_without_eps_asks_for_a_filing_gap(snapshot):
    with pytest.raises(ValueError, match="filing gap"):
        compute_multiple("AAA", "pe", None, as_of=AS_OF, snapshot=snapshot)


# ---------- data guards (non-positive prices, stale series, holes, warnings)


def test_a_window_with_a_negative_close_is_refused(snapshot):
    with pytest.raises(ValueError, match="non-positive close.*WTI on 2020-04-20"):
        return_stats(["WTI"], "3y", as_of="2021-12-31", snapshot=snapshot)
    with pytest.raises(ValueError, match="non-positive close"):
        portfolio_risk({"SPY": 0.5, "WTI": 0.5}, "3y", as_of="2021-12-31", snapshot=snapshot)
    with pytest.raises(ValueError, match="non-positive close"):
        stress_test({"WTI": 1.0}, "custom", start="2020-04-01", end="2020-05-29", as_of=AS_OF, snapshot=snapshot)


def test_a_window_after_the_negative_close_is_fine_and_carries_the_futures_warning(snapshot):
    rows = return_stats(["WTI"], "1y", as_of=AS_OF, snapshot=snapshot)
    assert all("not adjusted for rolls" in r["warnings"][0] for r in rows)


def test_portfolio_rows_name_every_future_in_the_weights(snapshot):
    rows = portfolio_risk({"SPY": 0.7, "Gold": 0.3}, "1y", as_of=AS_OF, snapshot=snapshot)
    var = _one(rows, "var", "PORTFOLIO", method="historical")
    assert var["weights"] == {"SPY": 0.7, "Gold": 0.3}  # mixed case kept: Universe v2 uses Gold, Brent
    assert var["warnings"] and var["warnings"][0].startswith("Gold:")
    assert "warnings" not in _one(portfolio_risk({"AAA": 1.0}, "1y", as_of=AS_OF, snapshot=snapshot), "var",
                                  "PORTFOLIO", method="historical")


def test_a_series_that_stopped_early_is_refused_not_silently_truncated(snapshot):
    with pytest.raises(ValueError, match="no recent prices for STALE.*2024-06-28"):
        portfolio_risk({"AAA": 0.5, "STALE": 0.5}, "1y", as_of=AS_OF, snapshot=snapshot)
    # Before it stopped, the same series is fine.
    portfolio_risk({"AAA": 0.5, "STALE": 0.5}, "1y", as_of="2024-06-28", snapshot=snapshot)


def test_a_window_with_a_hole_is_refused(snapshot):
    with pytest.raises(ValueError, match="missing prices inside the window: HOLEY"):
        return_stats(["HOLEY"], "5y", as_of=AS_OF, snapshot=snapshot)  # the window spans the 2021 hole
    return_stats(["HOLEY"], "3y", as_of=AS_OF, snapshot=snapshot)  # starts after it


def test_a_window_before_the_first_price_says_when_prices_start(snapshot):
    with pytest.raises(ValueError, match=r"no prices on or before 2018-12-31 for SPY \(first price 2019-01-01\)"):
        return_stats(["SPY"], "1y", as_of="2018-12-31", benchmark="", snapshot=snapshot)
