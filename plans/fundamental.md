# Fundamental agent

Anish and MinSung. Last updated 10 Nov 2026.

How this agent connects to the others is in [master.md](master.md). This file is how the agent itself is built. The guardrails in the master plan apply here: any finance question is in scope, a raw fact appears only when a tool returned it, and an opinion has to rest on cited facts.

## What it owns

The company filing. The source is the 10-K and the 10-Q.

It does:

- List the company's 10-Ks and 10-Qs.
- Return statement lines: revenue, expenses, assets, debt, cash flow, shares outstanding, EPS, as reported.
- Compute ratios that use only those lines: gross margin, operating margin, net margin, revenue growth across two filing periods, current ratio, debt to equity, interest coverage, ROE, ROA.
- Quote or paraphrase the business description, risk factors, and MD&A, with the accession number.

It does not:

- Prices, returns, volatility, Sharpe, beta, correlation, drawdowns, portfolio weights, VaR, or any other market-data calculation. That is Quant.
- Multiples that need a price: P/E, P/B, EV/EBITDA, dividend yield, market cap. This agent can hand over earnings, book equity, or shares. Quant supplies the price and combines them.
- Interest rates, Treasury yields, inflation, GDP, or a rates stress test. Interest expense on the income statement stays here. The Fed funds rate and the 10-year yield are Macro.
- Oil, gold, or bond prices. Exxon's 10-K is here. The oil price is Quant.
- A buy, a sell, or a recommended weight. It returns the filing evidence and stops.

Management discussing rates or oil inside the MD&A is still a passage this agent can return. The passage is a quote. The rate and the oil price come from the other agents.

Two kinds of evidence, both traceable to a filing:

1. Structured numbers from the financial statements: income statement, balance sheet, cash flow, and the accounting ratios above. Nothing that needs a market price.
2. Short passages from the filing text: business, risk factors, MD&A. The agent quotes or paraphrases those passages and cites the form, the period, and the filing date.

A 10-K is the annual report. A 10-Q is the quarterly update. For a US operating company, two years of filings is about two 10-Ks and up to eight 10-Qs, plus any `/A` amendments. The latest 10-K already reprints two prior years of audited statements, so that window is enough for year-over-year comparisons.

The S&P 500 names are US operating companies, and almost all of them file a 10-K and 10-Qs. When the universe file is frozen, each name already has a tag: `10-K`, `20-F`, `40-F`, `fund`, or `no-filing`. The download only runs on `10-K`, `20-F`, and `40-F`. Foreign private issuers file a 20-F and 6-Ks. Canadian MJDS issuers file a 40-F. ETFs file N-PORT and N-CSR, which this agent does not parse in this pass.

`handle(request)` returns rows, passages, citations, and gaps. It does not call Quant or Macro. If the question needs a price or a macro series, the result includes the filing piece it has and a gap (`price`, `macro_series`, or `portfolio_math`). The coordinator sends that gap on. The signature stays this function when the validator and the feedback loops are added. Those read the result. They do not live in this package. The body is a tool-calling loop, described under How handle answers.

## Data

Use SEC EDGAR for the S&P 500 filers, filings dated from 1 Jan 2024 through the extraction date. Cache the result locally. The agent reads the cache. It does not call EDGAR while it is answering a question. Oil, gold, and bonds are not in this cache.

EDGAR is the source the course sheet names. It is free, it needs no API key, and it is the public record. Paid fundamentals APIs and Compustat are useful checks. They are not a substitute for the filing.

### What to download

About 500 companies changes the shape of the pull. Two years is roughly two 10-Ks and six to eight 10-Qs per company, on the order of 4,000–5,000 filings, plus amendments. Calling the live API once per company is still allowed (500 company-facts calls at the 10-request cap is about a minute), but the nightly bulk ZIPs are the cleaner way to get the numbers and the filing index in one shot. Filter them to the constituent CIKs and to filings on or after 1 Jan 2024.

| Need | Source | Practical size |
| --- | --- | --- |
| Filing list: form, filing date, period, accession number, document URL | `submissions.zip`, then keep our CIKs | The ZIP is about 1.5 GB. Our slice is small. |
| Statement numbers (XBRL facts) | `companyfacts.zip`, then keep our CIKs and facts filed since 2024 | The ZIP is about 1.3–1.4 GB. Our slice is a few hundred megabytes. |
| Narrative sections and the original report | Primary 10-K and 10-Q documents for those accessions. Skip exhibits. | A few GB for the whole S&P 500 over two years. Do this after a 20-name pilot, not on day one. |

Both ZIPs are rebuilt around 3:00 a.m. ET:

- `companyfacts.zip`: <https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip>
- `submissions.zip`: <https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip>

They contain no filing prose. Full-text 10-Ks and 10-Qs live as individual documents under `https://www.sec.gov/Archives/edgar/data/`. In 2025 the 10-K, 10-Q, 20-F, and 40-F family together was on the order of 28,000 filings (EDGAR Online's count). A complete-submission dump of every filer, with exhibits, is tens of gigabytes. We will not do that. We download primary documents for S&P 500 filers only.

### How to pull it

SEC fair-access rules, from <https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data>:

- Identify every request with a `User-Agent` that includes a name and an email.
- Stay at or under 10 requests per second.
- No API key, no daily quota.

Downloads need that identity in `EDGAR_IDENTITY`. That is the only setup step that is not code.

`https://www.sec.gov/files/company_tickers.json` maps ticker to CIK. The CIK in the URLs below is 10 digits with leading zeros. Dual share classes collapse to one CIK.

For the full index, download the two ZIPs and keep CIKs on the universe list. For a pilot, the same JSON is available one company at a time:

- History: `https://data.sec.gov/submissions/CIK##########.json`
- All standard-taxonomy XBRL facts: `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`

Filter filings to `10-K`, `10-K/A`, `10-Q`, and `10-Q/A` with a filing date on or after 1 Jan 2024. Keep the accession number, period of report, and primary document URL. Those fields are what a later answer cites.

Python libraries, both current as of this note:

- [edgartools](https://github.com/dgunning/edgartools) (`pip install edgartools`, import `edgar`). This is the one to start with. It resolves a ticker, lists filings, parses a 10-K or 10-Q into statements, and exposes sections such as business, risk factors, and MD&A. Call `set_identity("Name email")` once per session, or set `EDGAR_IDENTITY`. Docs, updated February 2026: <https://edgartools.readthedocs.io/en/latest/complete-guide/>.
- [sec-edgar-downloader](https://sec-edgar-downloader.readthedocs.io/en/latest/) if we want the raw files on disk and nothing else. `Downloader(name, email).get("10-K", ticker, after="2024-01-01", before="2026-11-08")` saves the submission. Parsing is then our job.

The first notebook should cover about 20 S&P 500 names, not the whole index: a filing index, one income statement as a dataframe, and one MD&A excerpt with the accession number attached. That sample is the proof of access the guidelines ask for, and it is public data, so it can live in the group repo. The bulk ZIP filter and the rest of the text download come after that sample checks out against sec.gov. The 20-name pull itself waits until two hand-checked fixtures parse. One of those two should be a company whose revenue tag is not `Revenues`.

### Other sources we checked

| Source | What it actually is | Fit for this agent |
| --- | --- | --- |
| SEC Company Facts / Company Concept / Frames APIs | Official JSON. Company Facts is one call per company. Frames aligns one tag to a calendar quarter across companies, which can disagree with a company's fiscal calendar. | Company Facts is the numbers layer. Frames is a poor fit for "this company's last fiscal quarter." |
| EDGAR full-index `master.idx` | Quarterly index of every filing since 1994: CIK, form, date, path. <https://www.sec.gov/Archives/edgar/full-index/> | A fallback index if `submissions.zip` is awkward to filter. The bulk submissions file is the one to try first. |
| EDGAR full-text search (EFTS) | Keyword search over filings. Live only, no bulk export. | A later search tool can hit the local cache instead. |
| WRDS Compustat (`comp.funda`, `comp.fundq`) | S&P's standardized annual and quarterly statements. Columbia subscribes. Filter `indfmt='INDL'`, `datafmt='STD'`, `consol='C'`. | A cross-check on the numbers, and a fallback if XBRL tags for one company are messy. `datadate` is the period end, not the day the public saw the filing. Pull a small extract once, outside the agent, and record the extraction date. The licence forbids redistributing raw WRDS data and forbids putting it in a public repo. |
| WRDS SEC Analytics Suite (`wrdssec`, cleaned text under `/wrds/sec/wrds_clean_filings`) | Pre-cleaned filing text, updated daily, plus sentiment and readability. It is a separate subscription. | The course WRDS sheet lists Compustat and Capital IQ. It does not list the SEC Analytics Suite. Check Get Data → Subscribed before planning on it. |
| Capital IQ on WRDS | Key developments, ratings, transcripts, Markit. Columbia subscribes. | Earnings-call transcripts, if we add them later. Same redistribution rules as Compustat. |
| Financial Modeling Prep | Aggregated statements, ratios, and filing metadata. Free tier about 250 calls/day. Paid plans from about $22/month. | Convenient, and one more vendor between us and the filing. Skip for the core path. |
| SimFin | Hand-checked standardized statements for about 5,000 US stocks. Free tier is personal or academic, about 5 years of history. | A clean numbers cross-check. It does not give us the 10-K prose. |
| Alpha Vantage, Massive (formerly Polygon) | Broad market APIs with a fundamentals add-on. Free tiers are too small for a real pull, and the statements are not the filing. | Leave them to whoever owns prices. |
| sec-api.io | Paid, pre-parsed filing JSON and bulk archives. Plans from about $49/month. | Worth it only if edgartools section parsing fails on our names and we do not want to write a parser. |
| Bloomberg terminal | Named in the proposal as a backup. | Manual, not a programmatic cache, and we cannot ship the data. |

## Where it sits in the repo

```
agent/fundamental/
  handle.py                # the function the coordinator calls
  prompt.md                # the system prompt for this agent's chat model
  ingest/                  # EDGAR pull and parse, not used at answer time
  store/                   # read the snapshot
  tools/                   # the tools below
data/fundamentals/         # the snapshot
tests/fixtures/fundamental/
tests/fundamental/
```

The instrument list is the shared `data/universe.parquet` from the master plan, not a second copy here.

## How the snapshot is stored

Three layers, joined by the accession number. The tools read this directory. They do not read the raw ZIPs, and they do not open a database server.

```
data/fundamentals/
  manifest.json                 # extraction date, SEC user-agent
  filings.parquet               # one row per 10-K / 10-Q / amendment
  facts.parquet                 # one row per XBRL fact we keep
  sections/{cik}/{accession}/{item}.md
  raw/{cik}/{accession}/primary.htm   # optional, so we can re-parse
```

`filings.parquet` is the catalog: CIK, ticker, form, filing date, period of report, fiscal year, fiscal period, accession number, primary-document URL. `list_filings` is a filter on this file.

`facts.parquet` is the only place a financial number lives. Long format, not one wide sheet per company: CIK, accession, form, filed, concept, taxonomy, unit, value, period start, period end. A tool pivots the rows it needs into an income statement, balance sheet, or cash flow. We keep the original tag (`Revenues` versus `RevenueFromContractWithCustomerExcludingAssessedTax`) on the row, so a citation can say which line it used. We do not also store a second copy of those statements as CSV. Two copies drift.

Keep every fact whose filing date is on or after 1 Jan 2024, including comparison columns for earlier fiscal years. A 10-K filed in February 2025 reprints the two prior years. Dropping those rows because the period ended in 2023 throws away the year-over-year numbers inside the filing we just downloaded.

`sections/` is one Markdown file per section per filing (business, risk factors, MD&A). A short header at the top carries the same citation fields as the catalog, then the text. `get_filing_section` opens that file. Markdown is there so we can open a section and check it against sec.gov without a query. Raw HTML stays in `raw/` only as the input to the parser. The agent does not read HTML.

Ratios are not stored. `compute_ratios` calculates them from the fact rows at answer time. The evaluation reruns that same function on the same file.

If the same period shows up in a 10-Q and a later 10-K, both rows stay. The tool keeps the row with the latest filing date on or before an `as_of` date. The default `as_of` is the day of the question.

Parquet fits the fact table because it is a few columns and a lot of rows, and the rest of the project already lives in pandas. The SEC's own company-facts JSON is the wrong thing to keep: each file is the company's entire history, and a question about one line means opening a huge document.

Size, roughly: the filtered fact table is tens of megabytes. The section files for the whole S&P 500 over two years are a few gigabytes. That directory is gitignored. The repo gets the fetch script, `manifest.json`, and a sample of about 20 names so a grader can run a query without the full cache. The full cache can sit under `Related_To_Final_Project/` while we are building it.

SQLite would also hold these tables, and a `WHERE cik = ?` filter is the same cut. We are not moving the snapshot into SQL yet. The hard part of the next few weeks is checking that a parsed MD&A matches the filing, and a Markdown file is easier to open than a row. If the folder layout gets awkward once the tools exist, we load these same tables into one SQLite file and point the tools at it. That is a storage swap, not a new architecture. Postgres is out of scope, as in the master plan.

## Ingest, then serve

EDGAR is the source we download from. It is not the store the agent queries while it answers. An ingest job pulls the filings, parses them, and writes the snapshot. The tools read the snapshot. A question that waits on sec.gov fails in three ways that matter for this class: the SEC cap is 10 requests a second and a portfolio question can fan out across many names, a 10-K still has to be parsed and chunked before RAG can run, and a live pull on demo day can differ from the pull the evaluation used. The course sheet makes the same point about WRDS. Record the extraction date in `manifest.json`, and answer from that freeze.

A missing ticker can be filled on demand: fetch that one company, write it into the snapshot, then answer. That is a cache miss, not the normal path. The names in the query set are ingested before the demo.

## Retrieval

RAG is for the narrative, and only after the company is already known. A single index over every S&P 500 10-K and 10-Q is the wrong search. Two years of filings is on the order of 4,000–5,000 documents, and the risk-factor and MD&A sections chunk into something like a few hundred thousand pieces. Most of that text is boilerplate. A similarity search across all of it will mix Apple's China risk with someone else's.

The label that matters is the CIK, with the ticker and the company name stored next to it. The path `sections/{cik}/{accession}/{item}.md` is already that label. Every chunk keeps the same fields in its metadata: CIK, ticker, name, form, filing date, period end, accession number, item. The search tool takes a hard filter on CIK before it looks at similarity. Putting the company name inside the chunk text is a useful extra. It is not the filter. "Apple" shows up in other companies' filings as a customer and a supplier.

Name resolution happens before retrieval. The question "should I buy Apple" becomes ticker AAPL, then CIK 0000320193, and only then a search. The coordinator does that resolution against `data/universe.parquet` and passes the tickers on the request. This agent does not guess the universe from a phrase like "the big tech names."

Inside one company the search can shrink again. If the question is about risks, the filter is that CIK and Item 1A. If it names a year, the filter is that CIK and that period. RAG runs on whatever is left. A question that already names the section can skip similarity search and open the Markdown file.

Numbers stay out of the vector index. Revenue, assets, and cash flow come from `facts.parquet`. A retrieved paragraph is a quote with a citation. It is not the source of a figure in the answer.

`search_filings` already runs on the section files that exist. It cuts each section on its headings into pieces of about 180 words, copies the citation fields onto every piece, and ranks those pieces by word overlap. That ranker is temporary. The tests use it, because the tests do not load a model. Section files exist for two filings only: Apple's fiscal 2026 10-K, accession `0000320193-26-000026`, and Caterpillar's fiscal 2025 10-K, accession `0000018230-26-000008`. A narrative question about any of the other 18 pilot companies has nothing to search.

The embedding model is `BAAI/bge-small-en-v1.5`. It is local, English, and small enough to run on a laptop, and its 512-token context covers a piece of a few hundred tokens. We embed lazily, one CIK at a time, the first time a question needs that company's text, and we cache the vectors. The demo only embeds the names in the query set. We do not embed all 500 companies in advance. The index is one local table with a metadata filter, not a hosted vector service. The CIK filter still runs before any score. Step 11 below is the swap from word overlap to this model. The tool's arguments do not change. This model is not the chat model. It has no API key.

## Tools

Each tool reads the local snapshot. Each returns the number or passage plus the citation fields: ticker, form, period end, filing date, accession number.

The `period` argument is the company's fiscal period, not a calendar quarter. Values are `latest-annual`, `latest-quarter`, `fy2024`, or `fy2024q3`. Every returned row also includes `period_end`. `as_of` stays a separate argument.

The concept names, and the only names `get_financials` and `compute_ratios` use: `revenue`, `cost_of_revenue`, `operating_income`, `net_income`, `eps_diluted`, `total_assets`, `total_liabilities`, `stockholders_equity`, `cash`, `total_debt`, `current_assets`, `current_liabilities`, `interest_expense`, `operating_cash_flow`, `shares_diluted`. Each stored row keeps the original XBRL tag next to that name. A company that does not report a concept comes back as not found. Banks and insurers often have no cost of revenue, so gross margin is not found for them. We do not invent a second statement template for financial firms in this pass.

A company with one revenue tag uses that tag. Apple's fiscal 2026 10-K has `RevenueFromContractWithCustomerExcludingAssessedTax` and no `Revenues` fact. Caterpillar reports `Revenues` only. When the same period carries more than one revenue tag, `get_financials` picks the tag that appears at the most companies in the snapshot. A company counts once, however many filings use the tag. Walmart's fiscal 2026 10-K, accession `0000104169-26-000055`, has both `Revenues` ($713,163 million) and `RevenueFromContractWithCustomerExcludingAssessedTax` ($706,413 million) for the year ended 31 Jan 2026. The tool returns whichever of those two is used by more companies, and the row records the tag it used. If the counts tie, the concept list breaks the tie, with `Revenues` before `RevenueFromContractWithCustomerExcludingAssessedTax`, then `RevenueFromContractWithCustomerIncludingAssessedTax`, then `SalesRevenueNet`. The count comes from the snapshot the question is answered from, so a later ingest can change the winner.

1. `list_filings(ticker)` — the 10-K and 10-Q index for that name.
2. `get_financials(ticker, statement, period)` — income, balance sheet, or cash flow for a fiscal period, from the cached XBRL.
3. `get_filing_section(ticker, form, item)` — business, risk factors, or MD&A for one filing, read straight from the Markdown file.
4. `search_filings(tickers, query, item=None, period=None)` — search over the section pieces whose CIK is in `tickers`. `item` and `period` narrow it further when the question supports that. Each hit returns the passage plus the citation fields. The ranker is word overlap until step 11.
5. `report_gap(kind, name)` — records a `price`, `macro_series`, or `portfolio_math` gap. It does not fetch the missing fact. The chat model calls it when the question needs something this agent does not own.
6. `compute_ratios(ticker, period)` — the accounting ratios listed above, from the statement lines `get_financials` returned. We compute these in Python. We do not ask the model to do the arithmetic. The function has no price input, so it cannot compute P/E, market cap, a return, or a Sharpe ratio.

## Grounding

- The model never invents a revenue, margin, or share count. If the tool misses it, the answer says the filing did not yield that line.
- Ratios are computed in Python from retrieved lines, and the evaluation checks them against a direct pandas calculation on the same cache.
- The cache stores the filing date separately from the period end, so a question can avoid using a number before it was public.
- XBRL tag names differ across companies (`Revenues` versus `RevenueFromContractWithCustomerExcludingAssessedTax`). The parser maps the concept list and records which tag it used. If one period has more than one revenue tag, the tag used by more companies in the snapshot wins, and a tie follows the concept list. That choice is a known failure point and belongs in the failure analysis.
- A passage from `search_filings` is allowed in the answer only with its accession number and item. A number that appears inside that passage is still checked against `facts.parquet` before it is reported.
- If the question needs a price or a macro series, the result names the gap. It does not invent the price or the rate.

## How handle answers

`handle(request)` stays the only function the coordinator calls. The request still carries the question, the tickers, and `as_of`. The coordinator has already resolved the tickers. This function does not.

The body of `handle` is the tool-calling loop. The tools above did not change when that replaced the phrase list.

The loop is the shared one in `agent/loop.py`. This agent supplies `prompt.md` and its own tools. Quant and Macro will supply theirs. One chat model and one API key serve all three. The key is read from `.env`, which is gitignored. `.env.example` names `OPENAI_API_KEY` and does not hold the secret. The model is `gpt-5.6-terra` and the host is `https://api.openai.com/v1`. Both are set in code, and tool calls are sent with reasoning turned off, which is what that model requires on this endpoint. The embedding model used by `search_filings` is a different model. It stays local and does not use this key.

The loop works like this:

1. Send the system prompt, the question, the tickers, and `as_of`.
2. The model either calls one or more tools or returns a final message.
3. Run the real Python tool and append its return value. Then ask the model again.
4. Stop when the model returns a final message, or after eight tool calls, whichever comes first.

`prompt.md` tells the model what this agent owns. It says: call a tool for every line, ratio, and passage. Do not compute a ratio yourself. Do not state a number a tool did not return. A missing line stays not found. If the question needs a price, a macro series, or portfolio math, call `report_gap` and still fetch the filing piece this agent can return. Do not add a ticker that was not on the request. A passage is a quote, and a figure inside it is not a reported number unless `get_financials` returned that figure.

The rows, passages, citations, and gaps on the result are copied from the tool returns. They are not parsed out of the model's prose. The model's final message is the result text. Before it is returned, any number in that text that does not appear in a tool row is removed. The cap of eight calls is enforced by the loop, not by the model.

The tool tests never enter this loop. The loop itself is tested with a fake model that returns a scripted series of tool calls, so pytest does not need the API key and does not call the provider.

## Tests

Tests of the parser and the tools are written with each piece, and they run without the SEC and without a model. The oracle is a tiny fixture: one company checked by hand against its filing, plus a second company that uses a different revenue tag. Expected values for a few lines (revenue, net income, total assets, and one margin) are hardcoded from that check. The tool-calling loop is tested separately, with a fake model, as described above. A live call to the provider is manual and is not part of pytest.

Unit tests on the snapshot and the tools:

- A filing dated before 1 Jan 2024 is dropped. A prior-year column inside a 10-K filed in 2024 is kept.
- When a 10-Q and a later 10-K cover the same period, `as_of` returns the one that was already public.
- `get_financials` returns the hardcoded revenue, with the accession number and the original XBRL tag. The same check on the second company uses that company's tag.
- When one period has two revenue tags, `get_financials` returns the tag that appears at more companies in the snapshot. A tie follows the concept-list order. A company with only one of the tags still returns that tag.
- `compute_ratios` matches a margin calculated by hand from those rows.
- `compute_ratios` has no way to take a price. A call that asks for P/E, market cap, a return, or a Sharpe ratio fails rather than returning a number.
- `get_financials` does not return a price, a yield, or a macro series.
- `get_filing_section` returns a sentence that is in the fixture, with the item name.
- `search_filings` for the first company does not return a chunk from the second. That is the CIK-filter test.
- A missing line comes back as not found.

The rows this agent owns in `tests/queries.yaml` are listed in the master plan, and the figures those rows must match are in step 8. Assert the tool and the number, not the wording of the paragraph. "What is Apple's Sharpe ratio" and "What is the 10-year yield" must not call this agent. "Write a recipe for pasta" must not call it either. "What is duration?" can be answered as an explanation, and a worked number in that explanation still has to come from a tool.

## Build order inside this agent

Steps 1–7 are done. The snapshot was extracted on 10 Nov 2026. It has the 20-name pilot: statement facts for every name, and section Markdown for Apple's fiscal 2026 10-K and Caterpillar's fiscal 2025 10-K only. `search_filings` ranks those sections by word overlap. The tests run without the SEC and without a model.

1. Fixture universe of a few names, shared with `agent/universe.py`. Done. The file is the 20-name pilot, with GOOG and GOOGL on CIK `0001652044`.
2. Ingest and store for the two hand-checked companies. Tests on the parser and `get_financials`. Done. Apple's revenue tag is `RevenueFromContractWithCustomerExcludingAssessedTax`. Caterpillar's is `Revenues`.
3. `compute_ratios` and `list_filings`. Done.
4. Section Markdown and `get_filing_section`. Done for the two 10-Ks above.
5. `handle.py`, which fills citations and gaps. Done.
6. The 20-name sample, checked by hand against sec.gov. Done for revenue, net income, and total assets on each company's latest 10-K.
7. `search_filings`, after the statement tests pass. Done. The ranker is word overlap. The CIK filter is tested. Embeddings are step 11.

8. The fundamental rows in `tests/queries.yaml`. Done. This file is the shared query list from the master plan. This step writes every row, and it asserts only the rows this agent owns. The assertion calls the tools on the current snapshot. It checks the tool, the number or the accession, and the gaps. It does not check the wording, and it does not load a model. `as_of` on these rows is `2026-11-10`. The same rows are run through `handle` in step 9.

   Rows this agent must pass:

   - "What was Apple's revenue last fiscal year?" `get_financials`. Value `478834000000`, tag `RevenueFromContractWithCustomerExcludingAssessedTax`, accession `0000320193-26-000026`, period end `2026-09-26`.
   - "What was Apple's gross margin?" `compute_ratios`. The ratio equals (revenue − cost of revenue) / revenue from the fiscal 2026 lines, 478,834 and 245,232 million, on that same accession.
   - "What does Apple's 10-K say about China?" `search_filings`. A passage contains "China" and cites accession `0000320193-26-000026`. Caterpillar's accession `0000018230-26-000008` is not in the result.
   - "What is Apple's P/E?" `get_financials` returns diluted EPS, and the result carries a `price` gap for AAPL. The result does not contain a P/E.
   - "What is Apple's revenue?" run against a fixture snapshot that has Apple's filing and no revenue fact. The line is not found. The result does not invent a number. This row does not use `data/fundamentals`.
   - "What was Exxon's revenue, and what did oil do?" The oil half is a `price` gap named oil. The revenue half is not asserted until step 12. The ticker file maps XOM to ExxonMobil Holdings, CIK `0002115436`, while the operating company's recent filings are Exxon Mobil Corp, CIK `0000034088`. This package does not call Quant.

   Rows written into the same file and not executed here: "What is Apple's Sharpe ratio over the last year?" is Quant. "What is the 10-year Treasury yield?" is Macro. "What is duration?" is an explanation with no tool figure. "Write a recipe for pasta." is refused by the coordinator, and no subagent is called. Those wait for the agents that own them.

9. Replace the phrase matcher in `handle` with the tool-calling loop. Done. `prompt.md`, `report_gap`, and the shared loop are in place. `.env.example` names `OPENAI_API_KEY` and holds no secret. The model and the host are set in code. The phrase lists are gone. A fake model returns the tool calls for the fundamental rows the current snapshot can answer, and the tests check the number or the accession. Apple's P/E comes back with diluted EPS and a price gap, and without a multiple. The China row cites `0000320193-26-000026` and does not cite Caterpillar. Pytest does not call the provider.

10. Section text for the other 18 pilot companies. Download the primary document of each company's latest 10-K, the accession already checked in step 6, and run the existing section parser. Keep business, risk factors, and MD&A. Do not download exhibits, and do not download the 10-Qs in this step. Check one sentence from each section against the filing on sec.gov. If the parser misses a section, fix the parser and re-read the Apple and Caterpillar files so those two do not regress. After this step, `get_filing_section` and `search_filings` work for every name in the pilot. The 10-Qs, and any earlier 10-K, wait for step 14.

11. Swap the word-overlap ranker inside `search_filings` for `BAAI/bge-small-en-v1.5`. The arguments stay the same. The CIK filter still runs first. Vectors are cached per CIK, the first time that company's text is searched, in a local table. A unit test still proves that a search for the first company returns nothing from the second, and it does that with vectors the test supplies, so pytest does not download the model. One check with the real model, run by hand and written down: the Apple China question still cites `0000320193-26-000026` and does not cite Caterpillar.

12. Freeze the S&P 500 universe. Commit a dated CSV of ticker and company name, and name the source of that list in the file header. Fill each CIK from `company_tickers.json`. Reject a row whose SEC title is a different company, and fix it by hand before anything is downloaded. XOM is the known case: the universe row is Exxon Mobil Corp, CIK `0000034088`, ticker XOM. Add the oil, gold, and bond rows the master plan already calls for, tagged `no-filing`, so this agent ignores them. This step does not download filings. The test checks that every `10-K` row has a 10-digit CIK, that tickers are unique, and that the file has one snapshot date. After the freeze, hand-check one Exxon revenue line the same way as the pilot, and then assert the Exxon half of the query row from step 8.

13. Bulk fact ingest for the frozen list. Download `companyfacts.zip` and `submissions.zip`, keep our CIKs, and keep the same filing rules: `10-K`, `10-K/A`, `10-Q`, `10-Q/A`, filing date on or after 1 Jan 2024, comparison columns included. The parser does not change. Re-run the 20 hand-checked lines after the load. A line that moves is a parser bug, not a new number. Record the extraction date in `manifest.json`. This write replaces `filings.parquet` and `facts.parquet`. It does not delete `sections/`.

14. Full text, one company at a time. The first time a question needs a company's prose and the section file is missing, download that CIK's primary 10-K and 10-Q documents with a filing date on or after 1 Jan 2024, parse the sections, and embed that CIK. Also download, ahead of the demo, every name that appears in `tests/queries.yaml`. Skip exhibits. The 20-name sample stays in the repo. The rest of the section text and the vector cache are gitignored. We do not download all 500 companies in advance.

The coordinator, Quant, Macro, and the validator are not steps in this file. `handle` already returns the gaps those agents fill.

## Open items

- Where the dated S&P 500 constituent list comes from. Step 12 needs a source named in the CSV header. It is not chosen yet.
- Whether MinSung and Anish split "download and parse" from "tools and routing," or share both.
- The oil, gold, and bond tickers that step 12 adds as `no-filing` rows. The master plan still has to name the instruments.
