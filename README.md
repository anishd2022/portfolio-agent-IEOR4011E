# Financial agent

Course project for IEOR 4011. A finance question is routed to one or more subagents. Fundamental reads company filings. Quant owns prices. Macro owns economy series. A validator writes the answer the user sees. The architecture is in [plans/master.md](plans/master.md).

Fundamental answers from a local SEC snapshot for a 20-company pilot: statement lines, accounting ratios, and short passages from the 10-K. Quant answers from a local price snapshot of the pilot stocks plus Universe A, 44 cross-asset ETFs (no crypto): returns, volatility, Sharpe, beta, correlation, VaR and CVaR, stress tests, and price multiples. Macro answers from a local FRED snapshot: Fed funds, 2-year and 10-year Treasury yields, CPI, real GDP, unemployment, and the 10y-minus-2y curve. The coordinator and validator are not built yet.

`MVP.ipynb` runs everything that exists, top to bottom. It is the team's runner until the coordinator and a dashboard exist.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Put an OpenAI key in `.env` as `OPENAI_API_KEY`. That file is gitignored. A live question needs the key. The tests do not.

Downloading filings also needs a name and email in `EDGAR_IDENTITY`. The SEC does not use an API key.

The price snapshot is built with `python -m agent.quant.ingest` (Yahoo, no key). That is also the live refresh path: re-run ingest and Yahoo fills the days after the Bloomberg cut.

```bash
# one-time: put the tracker export in the gitignored bloomberg folder, then splice + live-refresh
cp "Team 3 Portfolio Agent Tracker.xlsx" data/quant/bloomberg/all_assets.xlsx
python -m agent.quant.ingest --bloomberg-xlsx data/quant/bloomberg/all_assets.xlsx
```

The xlsx path reads the `All Assets` sheet (Universe v2). It skips the four rate series (Macro owns those via FRED) and anything with no Yahoo feed, never replaces a stock or ETF's adjusted Yahoo series with Bloomberg PX_LAST (which leaves out dividends), maps futures/FX/index symbols to Yahoo for the live tail, and merges into the existing snapshot. Keep Bloomberg files under `data/quant/bloomberg/`; that folder is gitignored because the licence bars redistribution. Do not commit a snapshot that was built from a Bloomberg splice.

The macro snapshot is built with `python -m agent.macro.ingest`. Put a free
`FRED_API_KEY` in `.env` and the ingest job automatically uses FRED's official
JSON API; without a key it uses the public CSV endpoint. FRED access is an
ingest job only—the answering agent reads the local snapshot and never makes a
live data request.

Run the no-key Macro demo with `python demos/macro_demo.py`. It uses a
prominently labelled synthetic fixture. After ingest, add `--snapshot
data/macro` to run the same agent path on real FRED observations.

## Tests

```bash
pytest
```

The tests read the snapshots in `data/` and do not call the SEC, Yahoo, or OpenAI. Quant's tests recompute every number with plain NumPy, separately from the tool code.

## Layout

- `agent/fundamental/` reads the snapshot and answers a filing question.
- `agent/quant/` reads the price snapshot and answers a market or portfolio question. `instruments.py` lists Universe A.
- `agent/macro/` reads the FRED snapshot and answers rates, inflation, growth,
  labor, and Treasury-curve questions.
- `agent/loop.py` is the tool-calling loop the subagents share.
- `data/universe.parquet` is the instrument list. `data/fundamentals/` is the filing snapshot. `data/quant/` is the price snapshot. `data/macro/` is the native-frequency FRED snapshot.
- `tests/queries.yaml` is the shared query list.
- `plans/` is the build plan. `resources/` holds the course handouts.
