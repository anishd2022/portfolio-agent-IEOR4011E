# Treasury-yield sensitivity model

## First supported case

Quant estimates the historical association between weekly adjusted security returns and weekly changes in the 10-year Treasury yield (`DGS10`). A request such as “How much will KO fall if Treasury yields rise 100 basis points?” maps to a **one-week** estimate for `KO` under a `+100 bp` DGS10 change. The one-week horizon is explicit because the question does not specify a different response horizon.

The model fits ordinary least squares with an intercept:

```text
weekly security return = intercept + beta * weekly DGS10 change (percentage points)
estimated impact = beta * (shock in basis points / 100)
```

The model requires at least 104 aligned weekly observations, uses only observations and prices available by `as_of`, and reports the estimation dates, sample count, beta per 100 bp, approximate 95% coefficient interval scaled to the requested shock, R-squared, and whether the shock exceeds every observed weekly DGS10 move in the estimation window. For a portfolio, it estimates each security and combines those estimates only with user-supplied weights that sum to one.

## LangGraph boundary

The central Coordinator remains the only coordinator. For an explicit yield shock, it can schedule Macro and Quant as separate parallel tasks. Macro supplies its cited point-in-time yield context. Quant reads the same frozen Macro Parquet snapshot directly for the regression input and uses the Quant price snapshot for returns. No agent calls another agent, no additional coordinator state is introduced, and the Quant-only graph continues to call the same `handle()` function. The full pipeline graph already supports parallel Macro and Quant tasks; the new graph test checks that both results survive.

## Interpretation limits

This is an observational one-factor association, not a causal rate model, forecast, or claim that a security will fall. It does not control for market, sector, earnings, credit, policy, or other concurrent moves. The confidence interval describes coefficient uncertainty under the fitted linear model; it is not a complete predictive interval for realized security returns. The extrapolation flag is especially important for large shocks such as 100 bp if the historical weekly rate changes were much smaller. If coverage or fit inputs are inadequate, the tool returns a reason and no numerical estimate.

## Next extensions

1. Expand the fixed evaluation set to more sectors and paraphrases.
2. Compare alternative-frequency sensitivities and add market/sector controls.
3. Revisit the predeclared model-acceptance thresholds with the project team before promoting any estimate to a stress-test result.

## Reproducing the first validation

Run this from the repository root; it uses the checked-in snapshots and makes no network or LLM calls:

```bash
python -m agent.quant.tools.rate_validation \
  --tickers KO PEP \
  --as-of 2026-11-10 \
  --output evals/results/rate_sensitivity_validation_2026-11-10.json
```

The evaluator freezes the latest 52 complete weekly observations as holdout, trains expanding-window regressions using only earlier weeks, and compares zero-return, training-mean, and DGS10 OLS predictions. Stability uses trailing 2/3/5-year windows, re-estimated every 13 weeks. Acceptance and stability rules are included in the JSON output.

### First run on the checked-in snapshots

The 52-week holdout runs from 2025-11-14 through 2026-11-06. Error figures below are percentages of weekly return; lower is better.

| Ticker | Baseline / model | MAE | RMSE | Beats training-mean rule? |
|---|---|---:|---:|---|
| KO | Zero return | 2.018% | 2.580% | — |
| KO | Training mean | 1.968% | 2.533% | baseline |
| KO | DGS10 OLS | 1.970% | 2.543% | No |
| PEP | Zero return | 2.243% | 3.001% | — |
| PEP | Training mean | 2.260% | 3.002% | baseline |
| PEP | DGS10 OLS | 2.256% | 2.998% | Yes, narrowly |

Both tickers had beta sign changes across the rolling estimates. The maximum/minimum absolute beta ratios were approximately 381.91 for KO and 91.75 for PEP. Under this first run, the model does not demonstrate stable sensitivity; PEP's small error improvement does not outweigh that stability warning. This is a diagnostic result, not evidence of a reliable rate-stress model.
