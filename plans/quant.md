# Quant agent

Mo. Last updated 21 Nov 2026. The 7 Nov session listed MinSung as Quant lead; confirm the split now that MinSung is on Fundamental.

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

44 instruments across equities, sectors, rates and credit, commodities, and FX. No crypto. They are listed in `agent/quant/instruments.py` and written into `data/universe.parquet` next to Fundamental's filers (`python -m agent.quant.instruments`). 29 are tagged `core`; build and test on those first.

| Sleeve | Instruments |
|---|---|
| Equity, broad and regional | SPY, QQQ, IWM, EFA, EEM, EWJ, FEZ, FXI, VNQ |
| Equity sectors | XLK, XLF, XLE, XLV, XLI, XLU, XLP, XLY, XLB |
| Rates and credit | BIL, SHY, IEF, TLT, TIP, AGG, LQD, HYG, EMB |
| Commodities | DBC, USO, BNO, UNG, GLD, SLV, PPLT, CPER, DBB, DBA, CORN, WEAT, SOYB |
| FX | UUP, FXE, FXY, FXA |

They are ETFs, not futures. Yahoo's futures tickers splice the front-month contract with no roll adjustment. From 2010 to 2026, CL=F and USO daily returns differ by more than 3% on 50 days, and CL=F closed at -37.63 on 20 April 2020. That breaks any return-based risk number. Bloomberg's generic futures roll on different rules, so Bloomberg history extended with Yahoo would also jump at the join. ETF returns splice cleanly and are what an investor can hold, roll costs included. Each instrument also records its Bloomberg ETF ticker and the nearest generic future, for checks. Confirm those on the terminal.

The youngest history in Universe A is CPER (Nov 2011). Any multi-asset number uses only the days every named instrument traded.

The 21 Fundamental equities are priced too, so Quant can answer "Apple's Sharpe".

## Universe v2

The tracker's All Assets sheet, in `agent/quant/universe_v2.py`, kept to instruments with a live Yahoo feed so the snapshot refreshes every day. `python -m agent.quant.universe_v2` adds the ones not already in `data/universe.parquet` (25, tagged `no-filing`).

| Group | Instruments | What the price is |
|---|---|---|
| Stocks, ETFs | the 21 pilot stocks, SPY, QQQ, sector SPDRs | Yahoo adjusted closes only |
| Indices | SX5E, HSI, VIX | price indices, no dividends. VIX is not investable: a factor, not a position |
| FX | DXY, EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, USDCHF | spot, no carry |
| Futures | WTI, Brent, NatGas, HeatOil, Gold, Silver, Platinum, Palladium, Corn, Soybeans, Wheat, Coffee, Sugar, Cocoa, Cotton | front month, not adjusted for rolls |

Dropped on 13 Nov because Yahoo has no feed for them: MXEF and the Bloomberg bond total-return indices (LBUSTRUU, LUATTRUU, LUTLTRUU, LUACTRUU, LF98TRUU). After the last export they would go stale. AGG, TLT, IEF, LQD, and HYG cover the same exposures. Macro's four Bloomberg rate series stay in `MACRO_TICKERS` only so the ingest can skip them.

Futures rows carry a warning, and the prompt offers the ETF (USO, BNO, GLD, CORN) for a holding-period number. Tickers are case-sensitive: `Gold` is the future, `GLD` the ETF.

## Data

Yahoo Finance is the snapshot source. Bloomberg is the history and the check.

- `python -m agent.quant.ingest` pulls adjusted closes (splits and dividends) from 2006 for every ticker in the universe file and writes `data/quant/prices.parquet` and `manifest.json`.
- Before 6 pm New York time it stops at the previous close. A bar pulled during the session is a live quote, not a close.
- Every run merges into the existing snapshot: the tickers it pulls are replaced, the rest stay. `--replace-snapshot` writes only the pulled tickers.
- `--bloomberg-xlsx` (the tracker's All Assets sheet) or `--bloomberg-csv` splices a terminal export: Bloomberg returns up to its last date, Yahoo after, for indices, FX, and futures. The splice is on returns, because Yahoo rewrites its adjusted history after each dividend. Levels are rebuilt back from today's Yahoo close.
- Stocks and ETFs never take Bloomberg history. PX_LAST leaves out dividends: a test run took SPY's 5-year return from 72.94% to 61.75%. They always come from Yahoo's adjusted closes. Macro's rate series and any series with no Yahoo feed are skipped too. The manifest lists every skipped series under `skipped`, by reason.
- The seam check records, per spliced ticker, the largest daily-return gap over the last 20 common days (flag above 0.2%) and the annualised return drift over every common day (flag above 0.5%). The drift catches a source without dividends, which the daily gaps miss.
- `data/quant/bloomberg/` is gitignored. The terminal licence bars redistribution. The committed snapshot is Yahoo only, and `tests/quant/test_universe_a.py` checks it.
- The manifest also lists any day with a move above 50% or a non-positive close. Nothing is dropped from the snapshot; the tools refuse the windows (below).

Refresh with `python -m agent.quant.ingest --update` after 6 pm New York. For every stored ticker it fills the days since the last stored close and, once, looks for history back to `--start` (2006 by default). What Yahoo answered is kept in the manifest's `history_checked`, so a fund that launched later is not asked again. `--update --ticker NVDA` adds a ticker that is not stored yet. Rows are joined on returns, so Yahoo's dividend rescaling leaves no jump and an answer for an earlier `as_of` comes out the same (the 60/40 SPY/TLT VaR as of 10 Nov stayed 1.29% through the 16 Nov update).

By default the agent never calls Yahoo or Bloomberg while answering. Live fetching (16 Nov, `agent/quant/tools/live.py`) is the one exception, and it is off unless `.env` sets `QUANT_LIVE_FETCH=1`. With it on, a tool that needs days the snapshot lacks fetches them first: the days after the last stored close up to `as_of`, earlier history back to the window start, or a whole window for a universe ticker that is not stored (any S&P 500 filer). Each fetch is saved as its own file under `data/quant/live/` (gitignored), written to a temporary name and renamed, so parallel agents never write one file. Every row that uses a live day has `live_fetch: true` and a warning. `--update` folds the live files into the snapshot and deletes them. Evaluation runs keep it off.

## Conventions

Every Quant number follows these. The independent verifier assumes them.

- Adjusted closes, simple daily returns.
- Nothing after `as_of` is read. `as_of` defaults to the last date in the snapshot.
- A window is calendar time back from the end date: 1m, 3m, 6m, ytd, 1y, 3y, 5y, 10y, max. Explicit start and end dates also work.
- Annualisation uses 252 periods.
- Sharpe uses a risk-free rate the caller supplies, 0 by default, stated on the row.
- VaR and CVaR are positive loss fractions. Historical VaR at an h-day horizon uses overlapping h-day compounded returns. Monte Carlo draws 10,000 multivariate-normal paths from the sample mean and covariance with seed 7, so the number is reproducible. Normal draws understate fat tails; the answer says so when the two methods differ.
- Portfolios are rebalanced daily to the stated weights. Historical replays are buy-and-hold over the scenario window.
- Weights sum to 1. Missing weights are never assumed. Tickers are kept exactly as given.
- A window with a non-positive close is refused. WTI closed at -37.63 on 20 April 2020.
- A series whose last price is more than 7 days before the window end is refused, so a multi-asset number never quietly ends early.
- A window in which a series has a hole longer than 10 days is refused. Yahoo's platinum and palladium futures miss about two months at a time in 2007-2009, and a "daily" return across the hole is months of moves. Brent, EURUSD, and USDJPY have one 17-18 day hole each in 2008-09. Nothing after 2010 is affected.

## Tools

Each tool returns a list of rows with the same keys: `kind`, `ticker`, `metric`, `value`, `display`, `start`, `end`, `n_obs`, `found`, `snapshot`, plus the method and inputs. `display` is the value formatted for text. The shared loop lists any number in the model's answer that no tool returned on `LoopResult.unverified` (the text is left unchanged), so the prompt tells the model to quote `display`. `Result` does not carry that list yet, so the coordinator cannot see it; see open items. Rows on futures or VIX also carry `warnings`, which the answer must state.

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

All seven tools above run on `main` today. Checked 21 Nov on the snapshot, as of 2026-11-10: SPY one-year return 11.24%, volatility 13.67%, Sharpe 0.85, max drawdown -8.88%, beta and correlation (SPY/TLT 0.27); for 60/40 SPY/TLT over five years, 1-day 95% VaR 1.29% historical and 1.28% Monte Carlo, CVaR 1.79% and 1.60%, risk contributions 71.77% and 28.23%; the 2008 replay -22.62% and a 20% SPY fall -12.65%.

### Planned

Modelled on the course's Portfolio Analytics and Financial Performance Calculator components. Numbers still come only from code; Monte Carlo stays an option of `portfolio_risk`, not a separate tool.

| Tool | Adds | When |
|---|---|---|
| `return_stats` (extend) | Sortino, Calmar, alpha and beta against a benchmark with Newey-West standard errors, tracking error, information ratio, the standard error of Sharpe (Lo 2002) | Before 27 Nov |
| `portfolio_risk` (extend) | Parametric and Cornish-Fisher VaR; ES at 97.5%; stressed ES over 2008; component VaR; diversification ratio; a concentration index; Monte Carlo with Student-t draws and block bootstrap for multi-day horizons | Before 27 Nov |
| `backtest_var` | Kupiec and Christoffersen tests, Basel traffic-light zones | Before 27 Nov |
| `optimize_weights` | Minimum variance, maximum Sharpe, risk parity and equal weight side by side; Ledoit-Wolf shrinkage; weight caps; long only; efficient frontier. Reported as what the optimiser gives under stated assumptions, not a recommendation | After 30 Nov |
| `rate_shock` | Each holding's sensitivity to the 10-year yield, estimated from its returns against daily DGS10 changes, applied to a shock in bp | After 30 Nov; needs the handoff decision below |
| `volatility_forecast` | EWMA (lambda 0.94) and GARCH(1,1) with `arch`, as in Assignment 4 | After 30 Nov |
| `explain_moves` | Days beyond 2 standard deviations of the prior 60, tagged market, sector or stock-specific (from the course's weekly-stock-review skill) | With the sentiment agent |

Skills (procedures in markdown, loaded only when a question needs them): VaR reporting rules (method, window, confidence, horizon, and what VaR does not say); a portfolio review with stated thresholds for concentration, volatility, drawdown and risk balance (as the course's committee supervisor does); the rate-shock procedure.

Layout: the new tools go in `agent/quant/tools/` (`performance.py`, `backtest.py`, `optimize.py`, `rates.py`, `forecast.py`); the pure maths (VaR, ES, covariance shrinkage) moves to `agent/quant/risk/` with its own tests.

A rate shock in basis points needs the 10-year series, which is Macro's. Macro's snapshot has DGS10 and DGS2 daily since 13 Nov; until the handoff is decided, Quant reports a `macro_series` gap and can run a bond-price shock with TLT or IEF as the factor, labelled as such.

## Tests

`pytest tests/quant`, with no network and no model.

- A seeded synthetic snapshot (`tests/quant/conftest.py`). Every tool number is recomputed with plain NumPy/pandas in the test file, which does not import the tool helpers.
- The splice: a level mismatch between sources leaves no jump, disagreeing sources are flagged, and a price-only source is flagged by the drift check.
- The tracker ingest, end to end with Yahoo faked: SPY keeps its adjusted series, WTI is spliced, the 10-year rate is skipped, and a one-ticker refresh merges instead of wiping the snapshot.
- The guards: a negative close, a series that stopped early, and a hole are refused; futures rows carry the warning; mixed-case tickers survive.
- Mixed calendars keep Monday returns. The first prototype lost every Monday when a 7-day series sat in the panel.
- `handle` with a scripted model: tool numbers survive, invented numbers stay in the text (the loop lists them separately), missing weights become a `user_input` gap, a position not on the request is refused.
- `tests/quant/test_quant_queries.py` runs the `quant_run` rows of `tests/queries.yaml` on the real snapshot and recomputes each expected number from the raw parquet file. A price refresh does not break them.

## Work plan

| By | Quant | Needs from others |
|---|---|---|
| Done by 20 Nov | Snapshot (90 instruments, 2006 to 16 Nov 2026), the seven tools, `handle`, tests, `MVP.ipynb`, live fetch behind `QUANT_LIVE_FETCH`, the `--update` fix (PR #14) | |
| 21-22 Nov | Step-limit flag in the loop result; temperature 0 for evaluation runs; resolver "Do"; `window` on factor-stress rows; Quant tool descriptions (what, when, when not) | Anish reviews `agent/loop.py` |
| By 26 Nov | The three "before 27 Nov" tools above; 10 labelled Quant questions with answers computed independently | Cheryl reviews |
| 27 Nov | Spot-check the results tables against Bloomberg on Mo's machine (nothing from Bloomberg committed) | Sanskriti: the harness |
| 1-2 Dec | `optimize_weights`, `rate_shock`, `volatility_forecast` if time | Cheryl: the rate series |

## Open items

- `LoopResult.unverified` lists the numbers no tool returned, but no `handle()` copies it into `Result`, which has no field for it. The coordinator and validator cannot see an invented number. Adding `unverified` to `Result` in `agent/contract.py` and copying it in each `handle()` closes this; it is shared code, so agree it with Anish and Cheryl.

- How a yield shock reaches Quant. The data exists: Macro's snapshot has DGS10 daily from 2006 to 11 Nov 2026. The handoff is still open. Option A: Macro returns daily yield changes and the coordinator passes them in. Option B: Quant reads Macro's snapshot file read-only. A breaks no boundary but sends a long series through the request; B is simpler. Recommendation: B. Decide with Cheryl.
- Decided 16 Nov: "oil" and "gold" mean the ETFs (USO, GLD) by default, through `data/aliases.csv`. "Gold futures", "oil futures", or the typed symbol (Gold, WTI) means the front-month future. Quant owns the asset rows of that file; the coordinator reads it.
- `run` in `tests/queries.yaml` means Fundamental's runner. Quant rows use `quant_run`. The coordinator now routes, and `ask_financial_agent.py` calls whichever `handle()` the plan names. One runner keyed on `subagents` for `tests/queries.yaml` is still a later cleanup.
- Whether to commit `data/quant/prices.parquet` (about 5.5 MB) or a smaller public sample.
