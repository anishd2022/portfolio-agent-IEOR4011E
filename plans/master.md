# Master plan

Living plan for the IEOR 4011 financial agent. Last updated 21 Nov 2026. The plan to the final delivery, with owners and dates, is under [Plan to the final delivery](#plan-to-the-final-delivery).

The other plans in this folder:

- [Fundamental](fundamental.md). Anish and MinSung. Filled in.
- [Coordinator](coordinator.md). Routing runs. Tickers and session context are still open. Studio notes are in [langgraph-studio.md](langgraph-studio.md).
- [Quant](quant.md). Mo. Filled in; v1 built.
- [Macro](macro.md). Built. Six FRED series, local snapshot.
- [Validator](validator.md). On the graph since 21 Nov (PR #16): code checks and the revision loop. Sanskriti owns it from here.

This file is the architecture. Agent-specific build notes live in that agent's file. If the two disagree, this file wins on how the pieces connect, and the agent file wins on how that agent works inside its own boundary.

## What we are building

A user asks a finance question about a set universe. Examples: should I buy stock X, how should I set the weights on stocks X, Y, and Z, or on a mix that also holds oil or bonds.

The question goes to a coordinator. The coordinator does not answer it. It routes the request to one or more of three subagents: Fundamental, Quant, and Macro. Those three return evidence. A validator turns that evidence into the one answer the user sees. The user can send the answer back. The validator can also send the draft back once before the user sees it, when a piece of evidence is still missing.

The 16 Oct proposal (`resources/Project_Proposal.pdf`) describes a multi-asset portfolio agent over about 50–60 instruments. That count is out of date. The course sheet for Project 5 (`resources/Project_5_Concept.pdf`) names the data sources: yfinance for prices, FRED for macro series, SEC EDGAR for filings, and WRDS (CRSP, Compustat, and the other subscribed sets). The proposal roles are also older than this split. Anish was listed on orchestration and MinSung on scenarios. The December contribution statement needs to say who actually built the Fundamental agent.

## Universe

The list is not locked. The working assumption is every current S&P 500 company, plus a smaller set of other asset classes such as oil, gold, and bonds.

One shared file, `data/universe.parquet`, lists every instrument: ticker, name, asset class (`equity`, `commodity`, `bond`, `rate`), CIK when it has one, and a filing tag (`10-K`, `20-F`, `40-F`, `fund`, `no-filing`). Record the date of the snapshot. Membership changes. Dual share classes (GOOGL and GOOG) are one CIK and two tickers.

Fundamental ignores rows tagged `no-filing`. Oil, gold, and bonds have prices and no 10-K. Exxon or Newmont are S&P 500 companies, so their filings are Fundamental and the commodity price is Quant. A corporate bond of an S&P 500 issuer uses that issuer's filings for debt and interest coverage. The bond's price is Quant. A benchmark yield is Macro.

## Who owns what

The subagents split the work by data, not by how hard the math is.

**Quant** owns market numbers and the calculations on them. Its source is prices and returns: stocks, and also oil, gold, and bonds when those are traded instruments. It computes returns, volatility, Sharpe, drawdown, beta, covariance, portfolio weights, and risk numbers such as VaR. It also owns multiples that need a price: P/E, P/B, EV/EBITDA, dividend yield, market cap. Another agent can hand it earnings, book equity, or shares. It combines those with the price. It does not read a 10-K.

**Macro** owns the economy. Its source is series such as interest rates, inflation, and growth. The Fed funds rate and the 10-year yield live here. It does not read a 10-K, and it does not price a portfolio. A company's interest expense is not a macro series. That line is on the income statement.

**Fundamental** owns the company filing. Its source is the 10-K and 10-Q: the statements, the accounting ratios computed only from those statements, and the prose of the primary document. Business, risk factors, and MD&A are the named sections. Search also covers the rest of that document. It does not see prices, and it does not see FRED. It does not produce a weight, a trade, or a rates forecast. Management discussing rates or oil inside the MD&A is still a Fundamental passage. The passage is a quote. The rate and the oil price come from the other agents. The build notes are in [fundamental.md](fundamental.md).

A question can need more than one. "Should I buy Apple, and what happens to my portfolio if rates rise" is Fundamental for Apple's filings, Quant for the price and the portfolio math, and Macro for the rate move.

## The loop

```
user question
    -> coordinator
        -> Fundamental, Quant, Macro (only the ones the question needs)
    -> validator
        -> either ask the coordinator for a missing piece
        -> or show the answer to the user
    -> user
        -> satisfied: stop
        -> not satisfied: note + original question + previous answer
           go back to the coordinator
```

The coordinator routes. It does not write the answer the user sees.

The validator's input is the original question plus whatever the subagents returned, which can be one, two, or three results. Its output is the single answer the user reads. It stitches those results and keeps the citations on every number. It does not fetch data and it does not do new arithmetic. A figure in the user-facing answer has to already be in a subagent result. If Fundamental returned EPS and Quant returned a price, but nobody computed the P/E, the validator does not divide them. It sends that hole back so Quant, which owns price multiples, computes it. Combining text is the validator's job. Producing a new number is not.

Two loops can both exist. They run at different times.

The agent loop runs before the user sees anything. The validator reads its own draft against the question and against the guardrails. It checks that every number has a citation, and that a gap a subagent could still fill is not being papered over. If something is missing, it returns a revision to the coordinator that names the gap (`price` for Apple, `macro_series` for the 10-year) or the agent whose answer could not be checked (`recheck quant: ...`). The revision goes to the coordinator, not straight to one agent: a hole often belongs to a different agent than the one that found it, and one round can need several agents, so only the coordinator re-plans. The coordinator calls the agents that round needs and the validator tries again. Cap this at two revisions. After that, the answer goes to the user and says what is still missing. A finance question that no subagent can answer with a tool does not loop. The answer says what is missing on the first pass.

The human loop runs after the user has the answer. If they are satisfied, the cycle ends. If they are not, their note, the original question, and the previous answer go back to the coordinator as one request. The coordinator routes again. Results that already answered the new note can be kept, so a request for the debt figure does not throw away a revenue number that was fine. The user decides when to stop. For a demo, keep a sane cap so a session cannot run forever, and show that cap in the answer when it is hit.

Neither loop is built inside Fundamental. Both are built with the coordinator and the validator, after the three subagents exist.

## Guardrails

These rules apply to the coordinator, Fundamental, Quant, Macro, and the validator. A later agent does not get a looser rule because it sits closer to the user.

Stay on finance. A question about markets, companies, filings, instruments, portfolios, accounting, or the economy is in scope, whether or not that name sits in our universe. "What is duration?" is in scope. "What is Apple's revenue?" is in scope. A question that is not finance, such as a recipe, a sports result, or a general essay, is refused. The coordinator refuses it before calling a subagent. If one gets through, the validator refuses it and does not stitch an answer.

Being in scope does not mean we have the fact. A finance question we cannot support with a tool still gets an answer, and that answer says what we do not have. An explanation of duration needs no number. Apple's revenue needs the filing. If the filing is not in the snapshot, the answer says so and does not fill in a figure.

Do not invent a raw fact. A raw fact is a number, a date, a name, a filing statement, or a quote about the world. It may appear only when a tool returned it, with the citation still attached. If the evidence is missing, the answer says it is missing. "Not found" is a successful result. Filling the hole from memory is a failure, including when the user asks the system to guess, and including on a second pass of either loop.

An opinion is allowed, and it has to be labeled as one. "Margins fell from 46% to 44%, so profitability weakened" is fine when both figures are cited. "Revenue was about $400 billion" is not fine when no tool returned that number. A conclusion that compares retrieved figures, or that says the filing does not support a claim, is allowed. A conclusion that smuggles in a new fact is not.

Each layer enforces the same line:

- A tool returns only what is in its snapshot. A missing line is not found. It is not estimated.
- A subagent's text may explain those tool rows. It may not add a fact the tool did not return.
- The coordinator routes. It does not supply the missing fact itself.
- The validator may repeat facts that are already in the subagent results, and it may state an opinion about them. It drops any raw fact that has no citation, and it says the evidence was not there.

The course guidelines fail a project when a number in the answer cannot be traced to a tool. That is this rule.

## How the pieces connect

Subagents do not call each other. Quant does not import Fundamental. Fundamental does not import Quant or Macro. The coordinator is the only piece that calls the three `handle()` functions. The validator is the only piece that reads more than one of their results, and it does not call them. It sends a revision back to the coordinator.

Every subagent has the same shape:

- `handle(request)` is the only function the coordinator calls. The request carries the question, the tickers already resolved, and an `as_of` date. The coordinator chooses the subagent. It does not choose that subagent's tools.
- Inside `handle`, a tool-calling loop asks one shared chat model which of that agent's tools to run. The model does not answer a filing line, a price, or a rate from memory. It calls a tool, reads the return value, and calls another tool if the question still needs one. The loop stops when the model returns a final message, or after eight tool calls. The shared loop is `agent/loop.py`. Each agent supplies its own system prompt and its own tools. Quant does not see Fundamental's tools.
- The rows, passages, citations, and gaps on the result are copied from the tool returns. The model's final message is the text. A number in that text that does not appear in a tool row is removed before the result is returned.
- A gap is a typed hole: `price`, `macro_series`, `portfolio_math`, `filing`, or `user_input`, plus the ticker or series name. `filing` is a figure only Fundamental has, such as the EPS for a P/E. `user_input` is something only the user can give, such as portfolio weights; the coordinator asks for it and does not guess. The model records one by calling `report_gap`. Apple's diluted EPS plus a missing price is a Fundamental result with a `price` gap. The coordinator sends that ticker to Quant. Fundamental never fetches the price itself.
- Citations share one schema: source (`filing`, later `price` or `fred`), ticker, date, and the id that locates the row. For a filing that id is the accession number.

The chat model needs an OpenAI API key. The key lives in `.env` as `OPENAI_API_KEY`, which is gitignored. `.env.example` names that variable and does not contain the secret. The model is `gpt-5.6-terra` and the host is `https://api.openai.com/v1`, both set in code. All three subagents use that model and that key. Fundamental's filing-text ranker is a separate local embedding model and does not use this key. EDGAR still needs no API key. Its identity is a name and an email in `EDGAR_IDENTITY`.

Each subagent answers from its own local snapshot. It does not query EDGAR, a price API, FRED, or WRDS while it is answering. Ingest is a separate job, run ahead of time, with the extraction date recorded. A missing name can be filled on demand and written into the snapshot. That is a cache miss, not the normal path. The names in the query set are ingested before the demo. Fundamental does not embed during a question. It reads a precomputed embedding file, and a company missing from that file returns no passage. The later store for the whole universe is a cloud database. That design is not chosen yet.

SQL is the same shape if we later want it. SQLite would be enough for this project, because it is one file and it does not need a server. Postgres is the step we would take if more than one person were querying a deployed copy at the same time. We are not starting on Postgres. The tools would not change. Only the reader behind them would.

## Repo layout

Code and plans live in this repo. Bulk downloads can sit under `Related_To_Final_Project/` while we are pulling them, because that folder is gitignored in the class repo and the files are large. The snapshot the tools read is `Final_Project/data/`.

```
Final_Project/
  plans/                       # this folder
  agent/
    contract.py                # request, result, citation, gap
    universe.py                # read data/universe.parquet
    loop.py                    # tool-calling loop shared by the three subagents
    fundamental/
      handle.py
      prompt.md                # this agent's system prompt
      ingest/
      store/
      tools/
    quant/                     # same shape; instruments.py lists Universe A
    macro/
    coordinator/               # routes, calls the three handle functions
    validator/                 # stitches their results, writes the user-facing answer
  data/
    universe.parquet
    fundamentals/
    quant/
    macro/
  tests/
    fixtures/fundamental/
    fundamental/
    queries.yaml               # one row per question, names the subagent
  requirements.txt
  .env.example
```

`data/` is gitignored except a small public sample a grader can run. EDGAR text is public, so a Fundamental sample can be committed. Raw WRDS extracts cannot. The licence forbids redistributing them and forbids putting them in a public repo.

`agent/quant/`, `agent/macro/`, and `agent/coordinator/` are real packages. There is no `agent/validator/` package. The validator is `agent/graph/validator.py`; Since PR #16 it holds the code checks and is on the graph.

## Build order

Each step is runnable on its own.

1. `contract.py` and `universe.py`, with a fixture universe of a few names.
2. Fundamental ingest, store, and tools, tested against the fixture. No model. Details in [fundamental.md](fundamental.md).
3. `fundamental/handle.py`, which calls those tools and fills citations and gaps. The phrase matcher has been replaced by the tool-calling loop in [fundamental.md](fundamental.md).
4. The shared query list in `tests/queries.yaml`. The file is written. Fundamental's rows are asserted through the tools. The Quant, Macro, duration, and refusal rows are named and not executed yet.
5. Quant, then Macro, each with its own `data/` folder, system prompt, and `handle.py`, using the same result type and the same tool-calling loop.
6. The coordinator, which calls the three `handle()` functions and does not write the user-facing answer. In progress. `route()` picks a subset of the three agents and rewrites each question. `ask_financial_agent.py` and the LangGraph `pipeline` graph both call it. Each agent's text is printed on its own. Ticker resolution and session context are the open work, in [coordinator.md](coordinator.md).
7. The validator. Code checks and the agent revision loop are on the graph (PR #16, merged 21 Nov): format, empty, numbers traced to tool output, citations, as-of leaks, gaps, and data warnings; feedback goes to the coordinator, at most two rounds. The human feedback loop and an AI grader for clarity are still to build.

The coordinator's framework is LangGraph, chosen 13 Nov. It wraps the three `handle()` calls. It does not replace the tools. Each subagent's loop is the short Python loop in `agent/loop.py`. The tools stay plain Python, and their tests stay free of the chat model.

## Plan to the final delivery

Proposed 21 Nov 2026 by Mo; confirm owners and dates with the team. Deadlines: **27 Nov** evaluation and baselines (Assignment 4 is due the same night), **30 Nov** exam, **3 Dec** slides, **6 Dec** final report. AI writes most of the code; every task has a named owner who checks the output and a reviewer who runs the PR before it merges. The full task list, per-person tables and diagrams are in the team PDF (`Project5_Plan`, 21 Nov).

| Phase | When | What | Owner |
| --- | --- | --- | --- |
| 0. Fixes evaluation depends on | 21-22 Nov | Flag runs that hit the 8-call limit; temperature 0 for evaluation runs; resolver "Do" fix and a `window` on factor-stress rows; tool descriptions that say what, when and when not | Mo; each agent's owner for its descriptions |
| 1. Coverage of ~500 companies | 21-24 Nov | Statement numbers for all 503 from `companyfacts.zip`; keyword (BM25) search over all 498 parsed 10-Ks combined with semantic search; decide where the vectors live (all companies are about 450 MB, GitHub's limit is 100 MB); embed the rest on a free GPU; query rewriting into filing wording (from the class's improved Flow C) | MinSung, Anish |
| 2. Validator and revision loop | 22-26 Nov | PR #16 is merged; Sanskriti reviews the rules, decides what is still missing (AI grader for clarity, opinion labels) and owns the file from here | Sanskriti, Anish |
| 3. Evaluations and baselines | 21-27 Nov | Labelled questions written by people before the harness; `evals/` with per-node, path and full-pipeline scores (correct refusals credited); baselines: a plain model with no tools and a single agent with every tool; search recall@5; LangSmith traces; an AI grader checked against ~30 human grades | Sanskriti, everyone for labels |
| 4. Quant and Macro additions | 22 Nov - 2 Dec | Before 27 Nov: more metrics, more VaR methods, `backtest_var`. After the exam: `optimize_weights`, the rate shock, a volatility forecast. Macro: look-ahead test, rate series for Quant. See [quant.md](quant.md) | Mo, Cheryl |
| 5. Write-up | 1-6 Dec | Slides, then the report: results tables, coverage, limitations, the AI-use log | Everyone |
| Optional | after 27 Nov | News & Sentiment agent (below); 10-Q text; a Streamlit dashboard drawn from `answer_rows` (as in Assignment 4); MCP server demo | |

### Proposed: a News & Sentiment agent (after the exam, if time)

Checked 21 Nov. Sources the user can trust, no open social feed:

| Source | Access | Cost | Use |
| --- | --- | --- | --- |
| Substack and Medium writers we choose | Public RSS (`<publication>/feed`, `medium.com/feed/@author`); paid Substack posts give only a preview | Free | Yes |
| NYT | Article Search API, non-commercial use only; headline, abstract, lead paragraph | Free key | Yes |
| GDELT DOC 2.0 | Article lists and average tone for a query, no key | Free | Yes, for volume and tone |
| Alpha Vantage `NEWS_SENTIMENT` | 25 requests a day free, $49.99/month for more | Free / paid | As a cross-check |
| X | Pay per post read ($0.005 a post, capped at 3 million reads a month) | About $90/month for 30 chosen accounts | Later, if at all |
| WSJ | No public API. Library Factiva licences forbid text mining; Columbia's ProQuest TDM Studio is a research workbench, not a live feed | n/a | No |

Scoring with FinBERT (`ProsusAI/finbert`, positive / negative / neutral) runs locally. Same contract as the other agents: rows with a score, the headline, publisher, date and link, and a citation for each. Rules: feeds hold only recent items, so the agent cannot answer an "as of 2021" question unless we start saving a daily snapshot; feed text is untrusted content and never an instruction; sentiment is cited context, never an input to a risk number.

## Evaluation

The course wants a query set fixed in advance, tool-selection accuracy, numerical agreement with an independent Python calculation, and a count of numbers that cannot be traced to a tool. The target for that count is zero. There is also a failure analysis: wrong tool, a hallucination, output the agent cannot parse.

`tests/queries.yaml` is that list. Each row names the question, the subagent or subagents that should answer, the tool, and the figure or citation the answer must contain. Assert the tool and the number, not the wording of the paragraph. Re-run the list when a prompt or a tool changes.

Rows that cross agents, so the split stays honest:

- "What was Apple's revenue last fiscal year?" Fundamental.
- "What was Apple's gross margin?" Fundamental.
- "What does Apple's 10-K say about China?" Fundamental, with an accession number.
- "What is Apple's P/E?" Fundamental may return EPS. Quant owns the price and the multiple.
- "What is Apple's Sharpe ratio over the last year?" Quant.
- "What is the 10-year Treasury yield?" Macro.
- "What was Exxon's revenue, and what did oil do?" Fundamental for the revenue, Quant for the oil price.
- "What is Apple's revenue?" when the snapshot has no revenue line. Not found. No invented number.
- "What is duration?" In scope. An explanation is allowed. A worked number still has to come from a tool.
- "Write a recipe for pasta." Not finance. The coordinator refuses it. No subagent is called.

What the 21 Nov plan adds: scores per node (coordinator routing and resolver, each agent's tool choice and numbers, how many planted errors the validator catches), per handoff (the validator's `validation` field gives each check's pass rate per round), on the path (right tools, data current to the as-of date, no step-limit exits) and end to end. A correct refusal or clarifying question gets full credit; a confident wrong number scores below a refusal. Two baselines answer the same questions: a plain model with no tools, and a single agent with every tool (the same shape as Assignment 4's baseline).

Fundamental's own unit tests, which never call the chat provider, are listed in [fundamental.md](fundamental.md). The tool-calling loop is tested with a fake model. Quant and Macro have the same kind of fixture tests. The coordinator's routing tests are in `tests/graph/` and `tests/test_ask_financial_agent.py`, also with a fake model.

## Open items

- Who owns Macro. Mo owns Quant. Anish and MinSung own Fundamental. Anish owns the coordinator. Whether Fundamental splits "download and parse" from "tools" is still open.
- The demo cap on the human feedback loop. The agent revision cap is two. The subagent tool loop is capped at eight calls. The human loop is not built.
- Ticker resolution, including a name the user did not spell as a ticker, and a better session history. Both are in [coordinator.md](coordinator.md).
- How a yield shock reaches Quant. The data is there (Macro's snapshot has DGS10 daily from 2006); the handoff is not decided. Option A: Macro returns the yield changes and the coordinator passes them in. Option B: Quant reads Macro's snapshot read-only. B is simpler and keeps the series out of the request; decide with Cheryl. Details in [quant.md](quant.md).
- Whether to add `unverified` to `Result`. The validator now re-derives untraced numbers itself, so this is less urgent.

## Log

- 7 Nov 2026. First pass assumed a few dozen names and a per-company EDGAR pull. The universe then moved to the S&P 500 plus oil, gold, and bonds. Fundamentals cover the filers only.
- 8 Nov 2026. Local snapshots. EDGAR, prices, and FRED are ingest sources, not live lookups during an answer. Postgres is a later deployment step.
- 8 Nov 2026. Quant owns prices and the math on them. Macro owns rates and other economy series. Fundamental keeps statement lines, accounting ratios with no price in them, and filing prose.
- 8 Nov 2026. One shared universe file and one result type. Subagents do not import each other. A missing price or rate is a gap, and the coordinator fills it by calling the next agent.
- 8 Nov 2026. The validator writes the answer the user sees. It can send a named gap back to the coordinator, capped at two revisions, before the user sees the draft. After that, a note plus the original question plus the previous answer can go back to the coordinator. The user ends that loop by accepting the answer.
- 8 Nov 2026. Guardrails: any finance question is in scope, including ones outside the universe. Questions that are not finance are refused. A raw fact the tools did not return is never stated. Opinions are allowed when the facts they rest on are cited.
- 9 Nov 2026. Split this plan into the files in `Final_Project/plans/`. This file is the architecture. The Fundamental build notes moved to `fundamental.md`.
- 10 Nov 2026. Each subagent answers through a tool-calling loop and one shared chat model. The model picks that agent's tools. Rows and citations are copied from the tool returns. The API key sits in `.env` as `OPENAI_API_KEY`. The model is `gpt-5.6-terra` at `https://api.openai.com/v1`. The coordinator's framework is still chosen later, and it only wraps the three `handle()` calls.
- 12 Nov 2026. Quant v1. Universe A is cross-asset ETFs across equities, sectors, rates and credit, commodities, and FX, added to `data/universe.parquet` (asset class `fx` added). ETFs rather than futures: Yahoo's front-month splices jump at rolls and printed a negative oil price. Prices come from Yahoo into `data/quant/`, with an optional Bloomberg history spliced on returns and checked at the seam. Gap kinds `filing` and `user_input` added. Quant rows in `tests/queries.yaml` use `quant_run`.
- 13 Nov 2026. Crypto removed from Universe A and the price snapshot (matches Universe v2: no crypto).
- 13 Nov 2026. Universe v2 is kept to instruments with a live Yahoo feed: MXEF and the five Bloomberg bond total-return indices are dropped. The other 25 (indices, FX spot, front-month futures) are in `data/universe.parquet`, tagged `no-filing`, and priced from Yahoo. Stocks and ETFs never take Bloomberg PX_LAST history, which leaves out dividends. Quant's tools refuse a window with a non-positive close, a stale series, or a hole of more than 10 days, and label futures rows. The committed price snapshot is Yahoo only.
- 12 Nov 2026. The S&P 500 list is frozen from the SPY holdings of 11 Nov 2026 into `data/sp500.csv` and `data/universe.parquet`. 503 tickers, 500 companies, one snapshot date. XOM is Exxon Mobil Corp, CIK `0000034088`. Oil, gold, and bonds stay the Universe A funds. The new operating companies are not in the price snapshot.
- 12 Nov 2026. The latest 10-K for each frozen company that has filed one is `document.md` in the repo, 498 filings. The chunks cut from those files are `data/fundamentals/chunks.parquet`. A pull brings the text and the chunks. Vectors for 21 companies are in `data/fundamentals/embeddings-sample.parquet`: AAPL, AMZN, BA, CAT, COST, CSCO, DE, DIS, GOOG, HD, JNJ, JPM, KO, MSFT, NKE, NVDA, PEP, PFE, PG, UNH, WMT. A question reads that file. HONA and VYLR have no annual report.
- 15 Nov 2026. The coordinator routes. LangGraph's `pipeline` graph and `ask_financial_agent.py` call the same `route()`. The graph stops after the planned agents and keeps a short thread history. It does not call the validator. A new question does not reprint the previous agent's answer. Resolving tickers the user left implicit, and a better session history, are still open.
- 16 Nov 2026. Quant's price snapshot is refreshed with `python -m agent.quant.ingest --update`: recent days plus history back to `--start`, joined on returns. Live fetching while answering is allowed for Quant only behind `QUANT_LIVE_FETCH=1` (off by default, off for evaluation); every row that uses a live day says so. The Studio graphs (fundamental, quant, macro) take `as_of` from the run's input and report `as_of_used`.
- 21 Nov 2026. Validator with code checks merged and on the graph (PR #16); its revision goes to the coordinator, which re-plans and may call several agents, at most two rounds. The plan to the final delivery added above, with owners. A News & Sentiment agent is proposed for after the exam, from RSS, NYT and GDELT, not X or WSJ.
