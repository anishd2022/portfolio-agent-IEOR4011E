# Financial agent

Course project for IEOR 4011. A finance question goes to a coordinator, which routes it to one or more subagents. Fundamental reads company filings. Quant owns prices. Macro owns economy series. The validator checks every subagent result and writes the single answer the user sees. A check another round could fix goes back to the coordinator. The architecture is in [plans/master.md](plans/master.md).

Fundamental answers from a local SEC snapshot of the pilot companies: statement lines, accounting ratios, and short passages from the 10-K. Quant answers from a local price snapshot of those stocks plus Universe A, 44 cross-asset ETFs (no crypto): returns, volatility, Sharpe, beta, correlation, VaR and CVaR, stress tests, and price multiples. Macro's approved point-in-time FRED/ALFRED catalog includes Fed funds, SOFR, 2-year/5-year/10-year Treasury yields, 10-year real yield and breakeven inflation, CPI, real GDP, unemployment, and the 10y-minus-2y curve. Macro selects the vintage available on the requested `as_of` date. The expanded series are ingested into the local snapshot in the next data-refresh step.

The coordinator is `agent/coordinator/`. It picks the agents and rewrites each question. It does not pick their tools. `python ask_financial_agent.py` runs the same pipeline as the LangGraph `pipeline` graph: the coordinator, the planned agents, then the validator. It prints the plan, then the one answer. A blank line ends the session. Until then a later question can refer to an earlier one. Ticker resolution and session context are still open; see [plans/coordinator.md](plans/coordinator.md).

`MVP.ipynb` runs the tools and each agent's `handle()` on their own. The routed path is the script and the pipeline graph.

## Setup

Python 3.12 or newer. `numpy==2.5.3` in `requirements.txt` does not install on 3.11.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` is gitignored. Copy the names from `.env.example` and fill in your own values.

- `OPENAI_API_KEY` is required for a live question. The coordinator, subagents, validator, and compiler use `gpt-5.6-luna` through the Responses API so function tools can run with the configured reasoning effort. Reasoning effort is medium by default and low for the compiler's straightforward synthesis step. Set `OPENAI_REASONING_EFFORT=low` in `.env` to use low effort for every component. The model name is fixed in `agent/loop.py`. Tests do not need the key.
- `FRED_API_KEY` is used only by macro ingest. Request a free key at <https://fred.stlouisfed.org/docs/api/api_key.html>. With the key, ingest uses FRED's JSON API. Without a key it uses the public CSV endpoint. Answering reads `data/macro/` and never calls FRED.
- `LANGSMITH_API_KEY` is required for LangGraph Studio. Create one at <https://smith.langchain.com/settings>. `langgraph dev` reads it from `.env`.

Downloading filings also needs a name and email in `EDGAR_IDENTITY`. The SEC does not use an API key. That variable is not in `.env.example`. Export it in the shell when you run ingest:

```bash
EDGAR_IDENTITY="Name email" python -m agent.fundamental.ingest --ticker AAPL
```

The snapshots the agents read are already in `data/`. Ingest rebuilds them.

The price snapshot is built with `python -m agent.quant.ingest` (Yahoo, no key). That is also the live refresh path: re-run ingest and Yahoo fills the days after the Bloomberg cut. Refresh it with `python -m agent.quant.ingest --update` (recent days plus earlier history). `QUANT_LIVE_FETCH=1` in `.env` lets Quant fetch missing days while answering; it is off by default.

```bash
# one-time: put the tracker export in the gitignored bloomberg folder, then splice + live-refresh
cp "Team 3 Portfolio Agent Tracker.xlsx" data/quant/bloomberg/all_assets.xlsx
python -m agent.quant.ingest --bloomberg-xlsx data/quant/bloomberg/all_assets.xlsx
```

The xlsx path reads the `All Assets` sheet (Universe v2). It skips the four rate series (Macro owns those via FRED) and anything with no Yahoo feed, never replaces a stock or ETF's adjusted Yahoo series with Bloomberg PX_LAST (which leaves out dividends), maps futures/FX/index symbols to Yahoo for the live tail, and merges into the existing snapshot. Keep Bloomberg files under `data/quant/bloomberg/`; that folder is gitignored because the licence bars redistribution. Do not commit a snapshot that was built from a Bloomberg splice.

The macro snapshot is built with `python -m agent.macro.ingest`. With a FRED API key, ingest records ALFRED vintage intervals and publication availability for point-in-time queries. Run the no-key Macro demo with `python demos/macro_demo.py`. It uses a prominently labelled synthetic fixture. `python demos/macro_demo.py --snapshot data/macro` runs the same agent path on the stored FRED/ALFRED snapshot without downloading data again.

## Ask a question

From the repo root, with the venv active and `OPENAI_API_KEY` set:

```bash
python ask_financial_agent.py
python ask_financial_agent.py "What was Coca-Cola's revenue last year?"
```

One agent at a time, without the coordinator:

```bash
python ask_fundamental.py
python ask_quant.py
python ask_macro.py
```

The pipeline can also be run from the command line:

```bash
python -m agent.graph.graph "What was Coca-Cola's revenue last year?"
```

## Local video demo

This separate browser UI calls the full LangGraph pipeline. On each Streamlit
server startup, it copies the committed Quant and Macro snapshots into a
git-ignored local panel, refreshes recent Yahoo prices and the already-loaded
FRED series, and appends the resulting observation versions to
`data/panel/market_data.sqlite`. The database records each observation date
separately from its retrieval/recording time and is append-only. Quant and Macro
snapshot readers use the database's latest captured versions; Parquet remains
the fallback and ingest-compatible snapshot. A request's as-of date is applied
locally; changing the date or asking another question does not trigger another
data download. If a provider refresh fails, the UI keeps using the last saved
panel and shows a warning. Only FRED series already present in the saved panel
are refreshed; a newly added catalog series still needs its initial historical
ingest. `FRED_API_KEY` in `.env` is needed to refresh Macro data with point-in-time
release vintages. Make sure
`OPENAI_API_KEY` is also set, then install the optional UI dependency and start it:

```bash
pip install -r requirements-demo.txt
streamlit run demos/streamlit_app.py
```

The page includes sample questions for Fundamental, Quant, and the Macro + Quant
rate-sensitivity workflow. It shows the final answer, which agents ran, citations,
validation status, and reported limitations. For node-by-node traces, use LangGraph Studio.

## LangGraph Studio

`langgraph` is in `requirements.txt`. The dev server is a separate package. Install it once in the same venv:

```bash
pip install "langgraph-cli[inmem]"
langgraph dev
```

That serves `http://127.0.0.1:2024` and reads `.env`, so both `OPENAI_API_KEY` and `LANGSMITH_API_KEY` have to be set. Chrome or Firefox: <https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024>. Safari needs `langgraph dev --tunnel`.

`langgraph.json` exposes four graphs. `pipeline` is the coordinator, then whichever of Fundamental, Macro, and Quant it planned. `fundamental`, `macro`, and `quant` are one agent each. Submit `{"question": "What was Coca-Cola's revenue last year?"}` or select `macro` and submit `{"question": "What was the 10-year Treasury yield on 2025-01-15?"}`. There is no validator node, and no combined answer. Notes are in [plans/langgraph-studio.md](plans/langgraph-studio.md). `.langgraph_api/` is local server state and is gitignored.

## Tests

```bash
pytest
```

The tests read the snapshots in `data/` and do not call the SEC, Yahoo, FRED, or OpenAI. Quant's tests recompute every number with plain NumPy, separately from the tool code. Coordinator tests are in `tests/graph/` and `tests/test_ask_financial_agent.py`, with a fake model.

## Layout

- `agent/fundamental/` reads the snapshot and answers a filing question.
- `agent/quant/` reads the price snapshot and answers a market or portfolio question. `instruments.py` lists Universe A.
- `agent/macro/` reads the FRED snapshot and answers rates, inflation, growth, labor, and Treasury-curve questions.
- `agent/coordinator/` resolves tickers and routes work to the specialist agents.
- `agent/graph/` is the LangGraph pipeline, including the coordinator, validator, and answer compiler.
- `agent/loop.py` is the tool-calling loop the subagents share.
- `ask_financial_agent.py`, `ask_fundamental.py`, `ask_quant.py`, and `ask_macro.py` are the command-line entry points.
- `data/universe.parquet` is the instrument list. `data/fundamentals/` is the filing snapshot. `data/quant/` is the price snapshot. `data/macro/` is the native-frequency FRED snapshot.
- `tests/queries.yaml` is the shared query list.
- `plans/` is the build plan. `resources/` holds the course handouts.
