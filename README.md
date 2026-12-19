# Financial agent

Course project for IEOR 4011. A finance question goes to a coordinator, which routes it to Fundamental (filings), Quant (prices), Macro (economy series), or more than one of them. The validator checks each result. A check another round could fix goes back to the coordinator. The compiler writes the one answer the user sees. The architecture is in [plans/master.md](plans/master.md).

Answers come from the local snapshots in `data/`. Asking a question needs `OPENAI_API_KEY`. Rebuilding a snapshot is a separate step, and the committed files are enough to run.

## Setup

Python 3.12 or newer. `numpy==2.5.3` in `requirements.txt` does not install on 3.11.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` is gitignored. Fill in your own values and leave the file uncommitted.

- `OPENAI_API_KEY` is required to ask a question. The coordinator, subagents, validator, and compiler use `gpt-5.6-luna`, set in `agent/loop.py`. Reasoning effort is medium by default and low for the compiler. Set `OPENAI_REASONING_EFFORT=low` to use low effort for every component. Tests do not need the key.
- `FRED_API_KEY` is for macro ingest only. Request a free key at <https://fred.stlouisfed.org/docs/api/api_key.html>. With a key, ingest uses the FRED API and stores ALFRED vintages. With no key it uses the public CSV endpoint, which has no vintage history. Answering reads `data/macro/` and does not call FRED.
- `LANGSMITH_API_KEY` is for LangGraph Studio. Create one at <https://smith.langchain.com/settings>.
- `EDGAR_IDENTITY` is a name and email for SEC EDGAR downloads. The SEC does not use an API key. Ingest reads it from `.env`. Answering reads `data/fundamentals/` and does not contact the SEC.
- `QUANT_LIVE_FETCH=0` by default. Set it to `1` to let Quant pull missing Yahoo days while answering. Evaluation runs leave it off.

Streamlit and Studio install extra packages. Those commands are under Run.

## Run

From the repo root, with the venv active and `OPENAI_API_KEY` set. The terminal script, the Streamlit app, and the LangGraph `pipeline` graph run the same path: coordinator, the agents it planned, validator, then compiler.

### Terminal

```bash
python ask_financial_agent.py
python ask_financial_agent.py "What was Coca-Cola's revenue last year?"
```

The script prints the plan, then the one answer. A blank line ends the session. Until then a later question can refer to an earlier one.

One agent, with no coordinator:

```bash
python ask_fundamental.py
python ask_quant.py
python ask_macro.py
```

The same pipeline as a one-shot command:

```bash
python -m agent.graph.graph "What was Coca-Cola's revenue last year?"
```

### Streamlit

The browser UI calls the full pipeline. On startup it copies the committed Quant and Macro snapshots into a gitignored panel at `data/panel/`, refreshes recent Yahoo prices and the FRED series already in that panel, and appends each observation to `data/panel/market_data.sqlite`. A later question on that server does not download again. If a refresh fails, the page keeps the last saved panel and shows a warning. `FRED_API_KEY` is what makes that macro refresh point-in-time. A series that is not already in the panel still needs the historical ingest under Data.

```bash
pip install -r requirements-demo.txt
streamlit run demos/streamlit_app.py
```

The page has sample questions for Fundamental, Quant, and the Macro plus Quant rate-sensitivity workflow. It shows the answer, which agents ran, citations, validation status, and limitations.

### LangGraph Studio

Studio is the node-by-node view of the same pipeline, plus one graph per agent.

```bash
pip install "langgraph-cli[inmem]"
langgraph dev
```

That serves `http://127.0.0.1:2024` and reads `.env`, so `OPENAI_API_KEY` and `LANGSMITH_API_KEY` both have to be set. Chrome or Firefox: <https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024>. Safari needs `langgraph dev --tunnel`.

`langgraph.json` exposes `pipeline`, `fundamental`, `macro`, and `quant`. Select `pipeline` and submit `{"question": "What was Coca-Cola's revenue last year?"}`. `pipeline` includes the validator and the compiler. `.langgraph_api/` is local server state and is gitignored. [plans/langgraph-studio.md](plans/langgraph-studio.md) describes an earlier pipeline that stopped before the validator. The graph `langgraph dev` loads is `agent/graph/graph.py`.

## Data

The snapshots the agents and tests read are already in `data/` (about 330 MB). A clone can answer questions and run `pytest` without downloading. That is larger than a small attachment, so each source, date range, and rebuild command is here. The repo has no WRDS, CRSP, Compustat, IBES, or Capital IQ extract.

| Snapshot | What is committed | Source and dates | Rebuild |
|---|---|---|---|
| Statement facts | 22 companies, 10-K and 10-Q, filed 2024-01-05 through 2026-11-04 | SEC EDGAR company facts. Extracted 2026-11-10. XOM appended 2026-11-12, DE on 2026-11-19. | `python -m agent.fundamental.ingest --ticker AAPL --ticker KO` |
| 10-K text and chunks | 498 companies. Filing dates 2025-09-26 through 2026-11-12. 492,547 chunks in `chunks.parquet`. | SEC EDGAR primary documents, universe frozen 2026-11-11. | `python -m agent.fundamental.ingest.tenk_text download` and `python -m agent.fundamental.ingest.tenk_text chunks`. See below. |
| Filing search vectors | 21 tickers in `embeddings-sample.parquet` | Local `BAAI/bge-small-en-v1.5` vectors of those chunks | `python -m agent.fundamental.ingest.embed_sample` |
| Prices | Pilot stocks, Universe A (44 cross-asset ETFs, no crypto), and mapped futures, FX, and indexes. `prices.parquet` is about 7 MB. | Yahoo adjusted closes, 2006-01-01 through 2026-11-16, pulled 2026-11-16. No API key. | `python -m agent.quant.ingest` and `python -m agent.quant.ingest --update` |
| Macro | Six series in `observations.parquet`: DFF, DGS2, DGS10, CPIAUCSL, GDPC1, UNRATE | FRED API with ALFRED vintages, requested 2006-01-01 through 2026-11-13 | `python -m agent.macro.ingest --transport api --start 2006-01-01` |

The companies are AAPL, AMZN, BA, CAT, COST, CSCO, DE, DIS, GOOG, HD, JNJ, JPM, KO, MSFT, NKE, NVDA, PEP, PFE, PG, UNH, WMT, and XOM. GOOGL is in the manifest and shares Alphabet's CIK with GOOG, so it is the same filing record. Statement lines and ratios are limited to these names. Search embeddings cover the same list except XOM. A GOOGL question still finds Alphabet's passages. A company outside the embedding file returns no passage. `data/fundamentals/vectors.parquet` is a local cache, gitignored, and the question path does not read it. Embedding the 21 names takes about 22 minutes on a laptop CPU.

The 10-K text is one `document.md` per company under `data/fundamentals/sections/{cik}/{accession}/`. The universe file has 572 rows. HONA and VYLR have no 10-K, so they have no file. The text store is the latest 10-K only: no exhibits and no 10-Qs. `chunks.parquet` is those documents cut at each Item heading and each short heading, then into pieces of at most 180 words with no overlap. The heading is placed in front of each piece, and most passages are short (median 33 words). Those files are the dataset a grader should use. `python -m agent.fundamental.ingest.tenk_text download` downloads the latest form 10-K filed by 2026-11-12 for each CIK in `data/sp500.csv` and skips a company that already has a file, so a full re-download starts from an empty `sections/` folder (or a new `--snapshot` path). `python -m agent.fundamental.ingest.tenk_text chunks` rebuilds `chunks.parquet` from the `document.md` files and reproduces the committed table. A new download can differ where the SEC has replaced a document, and the 20 pilot filings were first written with header fields from the facts catalog. `python -m agent.fundamental.ingest.sections --ticker TICKER --accession ACCESSION` parses one filing that is already in the 22-name catalog.

Prices in the repo list Yahoo as their only source. A Bloomberg terminal export can splice history for indexes, FX, and futures, and stocks and ETFs stay on Yahoo adjusted closes. Put any export under `data/quant/bloomberg/` (gitignored) and run `python -m agent.quant.ingest --bloomberg-xlsx data/quant/bloomberg/all_assets.xlsx`. Leave a Bloomberg-spliced snapshot uncommitted. The licence bars redistribution.

Macro's code catalog also lists DGS5, SOFR, DFII10, and T10YIE. Those four are not in the committed snapshot, so a point-in-time answer for them has no rows until they are ingested. The 10-year minus 2-year curve uses DGS10 and DGS2, which are in the file. Checkpoint commands for the four missing series are in [data/macro/README.md](data/macro/README.md). `python demos/macro_demo.py` runs on a labelled synthetic fixture. `python demos/macro_demo.py --snapshot data/macro` runs on the committed snapshot.

A later data pull can extend facts past these companies, embed the other 10-Ks, and add earlier years and 10-Qs. It can also finish the four missing FRED series. The agents would keep reading the same snapshot paths.

## Tests

```bash
pytest
```

The tests read the snapshots in `data/` and do not call the SEC, Yahoo, FRED, or OpenAI. Quant's tests recompute every number with plain NumPy, separately from the tool code.

## Layout

- `agent/fundamental/`, `agent/quant/`, `agent/macro/` are the specialists and their tools.
- `agent/coordinator/` picks the agents and rewrites each question. It does not pick their tools.
- `agent/graph/` is the LangGraph pipeline, including the coordinator, validator, and compiler.
- `agent/loop.py` is the tool-calling loop the subagents share.
- `ask_financial_agent.py`, `ask_fundamental.py`, `ask_quant.py`, and `ask_macro.py` are the command-line entry points. `MVP.ipynb` runs the tools and each agent's `handle()` on their own.
- `data/universe.parquet` is the instrument list. The other snapshots are described under Data.
- `evals/` is the evaluation runner, the datasets, and saved results. `plans/` is the build notes. `resources/` holds the course handouts.
