# Quant agent

Mo. Last updated 12 Nov 2026. The 7 Nov session listed MinSung as Quant lead; confirm the split now that MinSung is on Fundamental.

How this agent connects to the others is in [master.md](master.md). This file is how the agent itself is built. The guardrails in the master plan apply here.

## What it owns

Market prices and the math on them. It does:

- Return a price on a date.
- Compute total and annualised return, volatility, Sharpe, max drawdown, and beta.
- Compute correlations.
- Compute portfolio volatility, historical and Monte Carlo VaR and CVaR, and each position's share of risk.
- Run stress tests on prices: a historical replay, or a shock to one market factor.
- Compute multiples that need a price (P/E, P/B, dividend yield, market cap) from a filing figure it is handed.

It does not read a 10-K, call FRED, or call another agent. A missing filing figure, rate series, or set of weights comes back as a gap.

## Universe A

46 instruments across equities, sectors, rates and credit, commodities, FX, and crypto. They are listed in `agent/quant/instruments.py` and written into `data/universe.parquet` next to Fundamental's filers (`python -m agent.quant.instruments`). 30 are tagged `core`; build and test on those first.

| Sleeve | Instruments |
|---|---|
| Equity, broad and regional | SPY, QQQ, IWM, EFA, EEM, EWJ, FEZ, FXI, VNQ |
| Equity sectors | XLK, XLF, XLE, XLV, XLI, XLU, XLP, XLY, XLB |
| Rates and credit | BIL, SHY, IEF, TLT, TIP, AGG, LQD, HYG, EMB |
| Commodities | DBC, USO, BNO, UNG, GLD, SLV, PPLT, CPER, DBB, DBA, CORN, WEAT, SOYB |
| FX | UUP, FXE, FXY, FXA |
| Crypto | BTC-USD, ETH-USD |

They are ETFs, not futures. Yahoo's futures tickers splice the front-month contract with no roll adjustment. From 2010 to 2026, CL=F and USO daily returns differ by more than 3% on 50 days, and CL=F closed at -37.63 on 20 April 2020. That breaks any return-based risk number. Bloomberg's generic futures roll on different rules, so Bloomberg history extended with Yahoo would also jump at the join. ETF returns splice cleanly and are what an investor can hold, roll costs included. Each instrument also records its Bloomberg ETF ticker and the nearest generic future, for checks. Confirm those on the terminal.

The youngest histories are ETH-USD (Nov 2017), BTC-USD (Sep 2014), and CPER (Nov 2011). Any multi-asset number uses only the days every named instrument traded, so a window that names ETH starts in Nov 2017 at the earliest.

The 21 Fundamental equities are priced too, so Quant can answer "Apple's Sharpe".

## Data

Yahoo Finance is the snapshot source. Bloomberg is the history and the check.

- `python -m agent.quant.ingest` pulls adjusted closes (splits and dividends) from 2006 for every ticker in the universe file and writes `data/quant/prices.parquet` and `manifest.json`.
- Before 6 pm New York time it stops at the previous close. A bar pulled during the session is a live quote, not a close.
- `--bloomberg-csv data/quant/bloomberg/<file>.csv` splices a terminal export: Bloomberg returns up to its last date, Yahoo after. The splice is on returns, because Yahoo rewrites its adjusted history after each dividend. Levels are rebuilt back from today's Yahoo close. The manifest records, per ticker, the largest daily-return gap between the two sources over their last 20 common days and flags anything above 0.2%.
- `data/quant/bloomberg/` is gitignored. The terminal licence bars redistribution. Commit the Yahoo snapshot, never a Bloomberg export.
- The manifest also lists any day with a move above 50% or a non-positive close. Nothing is dropped silently.

Re-run the ingest at the end of a trading day to refresh. The agent never calls Yahoo or Bloomberg while answering.

## Conventions

Every Quant number follows these. The independent verifier assumes them.

- Adjusted closes, simple daily returns.
- Nothing after `as_of` is read. `as_of` defaults to the last date in the snapshot.
- A window is calendar time back from the end date: 1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, max. Explicit start and end dates also work.
- Annualisation uses 252 periods, or 365 for crypto on its own calendar.
- Sharpe uses a risk-free rate the caller supplies, 0 by default, stated on the row.
- VaR and CVaR are positive loss fractions. Historical VaR at an h-day horizon uses overlapping h-day compounded returns. Monte Carlo draws 10,000 multivariate-normal paths from the sample mean and covariance with seed 7, so the number is reproducible. Normal draws understate fat tails; the answer says so when the two methods differ.
- Portfolios are rebalanced daily to the stated weights. Historical replays are buy-and-hold over the scenario window.
- Weights sum to 1. Missing weights are never assumed.

## Tools

Each tool returns a list of rows with the same keys: `kind`, `ticker`, `metric`, `value`, `display`, `start`, `end`, `n_obs`, `found`, `snapshot`, plus the method and inputs. `display` is the value formatted for text. The shared loop removes any number in the model's answer that no tool returned, so the prompt tells the model to quote `display`.

| Tool | Answers |
|---|---|
| `get_price` | A close on a date |
| `return_stats` | Return, volatility, Sharpe, drawdown, beta |
| `correlation` | Pairwise correlation |
| `portfolio_risk` | Volatility, historical and Monte Carlo VaR/CVaR, risk contribution, dollar loss if a notional is given |
| `stress_test` | `gfc_2008`, `euro_crisis_2011`, `taper_tantrum_2013`, `oil_crash_2014`, `covid_2020`, `rates_2022`, `custom`, or `factor` (a ticker and a shock; returns beta and R squared per position, and flags R squared below 0.3) |
| `compute_multiple` | P/E, P/B, dividend yield, market cap from a supplied figure |
| `report_gap` | `filing`, `macro_series`, `user_input` |

`handle(request)` binds these to the request. Positions and weights may use only the request's tickers. A benchmark or a factor may be any instrument in the snapshot. Citations use `source="price"`, the snapshot id, and the window.

A rate shock in basis points needs the 10-year series, which is Macro's. Until Macro exists, Quant reports a `macro_series` gap and can run a bond-price shock with TLT or IEF as the factor, labelled as such.

## Tests

`pytest tests/quant`, with no network and no model.

- A seeded synthetic snapshot (`tests/quant/conftest.py`). Every tool number is recomputed with plain NumPy/pandas in the test file, which does not import the tool helpers.
- The splice: a level mismatch between sources leaves no jump, and disagreeing sources are flagged.
- Mixed calendars keep Monday returns. The first prototype lost every Monday when crypto's weekend rows were in the panel.
- `handle` with a scripted model: tool numbers survive, invented numbers are removed, missing weights become a `user_input` gap, a position not on the request is refused.
- `tests/quant/test_quant_queries.py` runs the `quant_run` rows of `tests/queries.yaml` on the real snapshot and recomputes each expected number from the raw parquet file. A price refresh does not break them.

## Work plan

| By | Quant | Needs from others |
|---|---|---|
| Fri 13 Nov | v1 done: snapshot, tools, `handle`, tests, `MVP.ipynb`. Run the `quant_run` questions with the live model and record the tool path for each. | |
| Wed 18 Nov | Bloomberg history export for Universe A, spliced, seam check clean. Add `optimize_weights` (minimum variance, maximum Sharpe, with bounds) for the "optimal weights" question. | |
| Fri 20 Nov | First end-to-end run through the coordinator. A rate shock in bp from Macro's 10-year series. | Macro: `data/macro/` with DGS10. Coordinator: passes EPS to `compute_multiple` and weights from the user. |
| After 20 Nov | Backtest of recommended portfolios against SPY: alpha, beta, drawdown. Extend prices to the frozen S&P 500 list. | Sanskriti: the evaluation set, with paraphrases. |

## Open items

- How a yield shock reaches Quant. Option A: Macro returns daily yield changes and the coordinator passes them in. Option B: Quant reads Macro's snapshot file read-only. A breaks no boundary but sends a long series through the request. Decide with Macro.
- The shared loop removes an unknown number but leaves its `%` sign behind. A one-line fix in `agent/loop.py`, shared code, so ask before changing it.
- `run` in `tests/queries.yaml` means Fundamental's runner. Quant rows use `quant_run`. One runner keyed on `subagents` would be cleaner once the coordinator exists.
- Whether to commit `data/quant/prices.parquet` (about 5.5 MB) or a smaller public sample.
