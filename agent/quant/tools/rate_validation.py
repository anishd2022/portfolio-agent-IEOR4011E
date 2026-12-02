"""Rolling out-of-sample and stability checks for the DGS10 sensitivity model.

Evaluation-only module. It reads the same local snapshots as the live tool and
never calls an LLM or a network source. Forecast folds are chronological.
"""

from __future__ import annotations

from pathlib import Path
import argparse
import json

import numpy as np
import pandas as pd

from agent.macro.tools import _data as macro_data
from agent.quant.tools import _data as quant_data

MIN_TRAIN_WEEKS = 104
TEST_WEEKS = 52
ROLLING_STEP_WEEKS = 13
STABILITY_WINDOWS_YEARS = (2, 3, 5)
MIN_STABILITY_ESTIMATES = 4


def evaluate_rate_sensitivity(
    tickers: list[str] | tuple[str, ...],
    *,
    as_of=None,
    snapshot: Path | str | None = None,
    macro_snapshot: Path | str | None = None,
    test_weeks: int = TEST_WEEKS,
) -> dict:
    """Evaluate DGS10 weekly return sensitivity with chronological holdouts.

    Expanding-window one-step forecasts are made for the final `test_weeks`.
    Three fixed baselines are reported: zero return, training-mean return, and
    OLS on weekly DGS10 changes. Stability uses trailing 2/3/5-year windows,
    re-estimated every 13 weeks. Thresholds are declared in the returned
    `rules` block and should be frozen before comparing model versions.
    """
    names = list(dict.fromkeys(str(t).strip() for t in tickers))
    if not names:
        raise ValueError("at least one security ticker is required")
    if test_weeks < 1:
        raise ValueError("test_weeks must be at least 1")

    panel = _weekly_panel(names, as_of, snapshot, macro_snapshot)
    if len(panel) < MIN_TRAIN_WEEKS + test_weeks:
        raise ValueError(
            f"Need at least {MIN_TRAIN_WEEKS} training weeks plus {test_weeks} test weeks; "
            f"found {len(panel)} aligned weekly returns."
        )

    forecasts = _rolling_forecasts(panel, names, test_weeks)
    performance = {
        ticker: _forecast_metrics(forecasts.loc[forecasts["ticker"] == ticker])
        for ticker in names
    }
    stability = {
        ticker: _stability(panel, ticker)
        for ticker in names
    }

    return {
        "as_of": str(pd.Timestamp(as_of).date()) if as_of is not None else None,
        "start": str(panel.index[0].date()),
        "end": str(panel.index[-1].date()),
        "n_weekly": int(len(panel)),
        "test_start": str(forecasts["date"].min().date()),
        "test_end": str(forecasts["date"].max().date()),
        "test_weeks": int(len(forecasts["date"].unique())),
        "method": "expanding-window one-step-ahead forecasts; weekly DGS10 changes and security returns",
        "baselines": ["zero_return", "training_mean", "dgs10_ols"],
        "performance": performance,
        "predictions": forecasts.assign(date=forecasts["date"].dt.strftime("%Y-%m-%d")).to_dict("records"),
        "stability": stability,
        "rules": {
            "minimum_training_weeks": MIN_TRAIN_WEEKS,
            "test_weeks": test_weeks,
            "rolling_stability_windows_years": list(STABILITY_WINDOWS_YEARS),
            "rolling_step_weeks": ROLLING_STEP_WEEKS,
            "minimum_stability_estimates": MIN_STABILITY_ESTIMATES,
            "predictive_pass": "DGS10 OLS MAE and RMSE must both be lower than training_mean baseline",
            "stability_flag": "flag if beta changes sign across estimates or max/min absolute beta ratio exceeds 2 when min is nonzero",
            "inference": "descriptive evaluation; no causal claim",
        },
        "snapshot": quant_data.snapshot_id(snapshot),
        "macro_snapshot": macro_data.snapshot_id(macro_snapshot),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate DGS10 weekly sensitivity out of sample.")
    parser.add_argument("--tickers", nargs="+", required=True, help="snapshot tickers, e.g. KO PEP")
    parser.add_argument("--as-of", default=None, help="point-in-time cutoff, YYYY-MM-DD")
    parser.add_argument("--test-weeks", type=int, default=TEST_WEEKS)
    parser.add_argument("--output", default=None, help="optional JSON output path; stdout if omitted")
    args = parser.parse_args()
    result = evaluate_rate_sensitivity(args.tickers, as_of=args.as_of, test_weeks=args.test_weeks)
    rendered = json.dumps(result, indent=2, default=str) + "\n"
    if args.output:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered)
        print(f"Wrote {target}")
    else:
        print(rendered, end="")


def _weekly_panel(tickers, as_of, snapshot, macro_snapshot) -> pd.DataFrame:
    prices = quant_data.prices(snapshot)
    known = set(prices["ticker"].astype(str).unique())
    missing = [ticker for ticker in tickers if ticker not in known]
    if missing:
        raise ValueError(f"no prices in the snapshot for: {', '.join(missing)}")

    rates = macro_data.series_frame("DGS10", as_of, macro_snapshot)
    cutoff = min(quant_data.end_date(as_of, snapshot), macro_data.cutoff(as_of, macro_snapshot))
    rates = rates.loc[rates["date"] <= cutoff]
    rate_weekly = rates.set_index("date")["value"].resample("W-FRI").last().dropna()

    returns = []
    for ticker in tickers:
        frame = prices.loc[(prices["ticker"] == ticker) & (prices["date"] <= cutoff), ["date", "close"]]
        weekly = frame.set_index("date")["close"].sort_index().resample("W-FRI").last().dropna()
        returns.append(weekly.pct_change().rename(ticker))

    panel = pd.concat([rate_weekly.rename("DGS10"), *returns], axis=1).dropna()
    # W-FRI bins are labelled by Friday even when the as_of cutoff is midweek.
    # Exclude that incomplete bin so no reported outcome is dated in the future.
    panel = panel.loc[panel.index <= cutoff]
    panel["dgs10_change_pp"] = panel["DGS10"].diff()
    return panel.dropna()


def _rolling_forecasts(panel: pd.DataFrame, tickers: list[str], test_weeks: int) -> pd.DataFrame:
    first_test = len(panel) - test_weeks
    records = []
    for index in range(first_test, len(panel)):
        train = panel.iloc[:index]
        test = panel.iloc[index]
        if len(train) < MIN_TRAIN_WEEKS:
            continue
        x_train = train["dgs10_change_pp"].to_numpy(dtype=float)
        X = np.column_stack([np.ones(len(train)), x_train])
        x_next = float(test["dgs10_change_pp"])
        for ticker in tickers:
            y_train = train[ticker].to_numpy(dtype=float)
            beta = np.linalg.lstsq(X, y_train, rcond=None)[0]
            records.append({
                "date": test.name,
                "train_end": train.index[-1],
                "ticker": ticker,
                "actual": float(test[ticker]),
                "zero_return": 0.0,
                "training_mean": float(y_train.mean()),
                "dgs10_ols": float(beta[0] + beta[1] * x_next),
                "beta_per_100bp": float(beta[1]),
                "training_weeks": len(train),
            })
    if not records:
        raise ValueError("No chronological forecast folds could be constructed.")
    return pd.DataFrame(records)


def _forecast_metrics(frame: pd.DataFrame) -> dict:
    output = {}
    actual = frame["actual"].to_numpy(dtype=float)
    for model in ("zero_return", "training_mean", "dgs10_ols"):
        error = frame[model].to_numpy(dtype=float) - actual
        output[model] = {
            "mae": float(np.mean(np.abs(error))),
            "rmse": float(np.sqrt(np.mean(error ** 2))),
            "mae_display": f"{np.mean(np.abs(error)) * 100:.3f}%",
            "rmse_display": f"{np.sqrt(np.mean(error ** 2)) * 100:.3f}%",
        }
    ols = output["dgs10_ols"]
    baseline = output["training_mean"]
    ols["beats_training_mean_mae"] = bool(ols["mae"] < baseline["mae"])
    ols["beats_training_mean_rmse"] = bool(ols["rmse"] < baseline["rmse"])
    ols["predictive_pass"] = bool(ols["beats_training_mean_mae"] and ols["beats_training_mean_rmse"])
    return output


def _stability(panel: pd.DataFrame, ticker: str) -> dict:
    estimates: dict[str, list[dict]] = {f"{years}y": [] for years in STABILITY_WINDOWS_YEARS}
    step = ROLLING_STEP_WEEKS
    for years in STABILITY_WINDOWS_YEARS:
        window_weeks = years * 52
        if len(panel) < window_weeks:
            continue
        for end_index in range(window_weeks, len(panel) + 1, step):
            window = panel.iloc[end_index - window_weeks:end_index]
            x = window["dgs10_change_pp"].to_numpy(dtype=float)
            if np.var(x, ddof=1) <= 1e-12:
                continue
            X = np.column_stack([np.ones(len(x)), x])
            y = window[ticker].to_numpy(dtype=float)
            beta = np.linalg.lstsq(X, y, rcond=None)[0]
            fitted = X @ beta
            total = float(np.sum((y - y.mean()) ** 2))
            r2 = 1.0 - float(np.sum((y - fitted) ** 2)) / total if total > 0 else 0.0
            estimates[f"{years}y"].append({
                "end": str(window.index[-1].date()),
                "beta_per_100bp": float(beta[1]),
                "beta_display": f"{beta[1] * 100:+.2f}%",
                "r2": r2,
                "n_obs": len(window),
            })

    summaries = {}
    all_betas = []
    for label, rows in estimates.items():
        beta_values = np.array([row["beta_per_100bp"] for row in rows], dtype=float)
        all_betas.extend(beta_values.tolist())
        summaries[label] = {
            "estimates": rows,
            "count": len(rows),
            "beta_min": float(beta_values.min()) if len(rows) else None,
            "beta_max": float(beta_values.max()) if len(rows) else None,
            "beta_mean": float(beta_values.mean()) if len(rows) else None,
            "beta_std": float(beta_values.std(ddof=1)) if len(rows) > 1 else None,
            "sign_changes": bool(np.any(beta_values > 0) and np.any(beta_values < 0)) if len(rows) else None,
        }

    finite = np.asarray(all_betas, dtype=float)
    nonzero_abs = np.abs(finite[np.abs(finite) > 1e-12])
    sign_changes = bool(np.any(finite > 0) and np.any(finite < 0)) if len(finite) else None
    ratio = float(nonzero_abs.max() / nonzero_abs.min()) if len(nonzero_abs) else None
    enough = len(finite) >= MIN_STABILITY_ESTIMATES
    flag = None if not enough else bool(sign_changes or (ratio is not None and ratio > 2.0))
    return {
        "windows": summaries,
        "all_window_sign_changes": sign_changes,
        "max_to_min_absolute_beta_ratio": ratio,
        "stability_flag": flag,
        "flag_reason": (
            "insufficient rolling estimates" if not enough else
            "beta changes sign across rolling estimates" if sign_changes else
            "absolute beta varies by more than 2x across rolling estimates" if ratio and ratio > 2 else
            "no flag under the predeclared rule"
        ),
    }


if __name__ == "__main__":
    main()
