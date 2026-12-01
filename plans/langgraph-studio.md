# LangGraph Studio and the coordinator

Last updated 16 Nov 2026. Studio exposes Fundamental-only, Macro-only, Quant-only, and pipeline graphs. The pipeline is the coordinator, then whichever of Fundamental, Macro, and Quant the coordinator planned. It stops there. Each agent's own result stays on that agent's node.

The validator is not on this graph. `agent/graph/validator.py` is untouched and stays Sanskriti's file. This slice is for seeing the route and reading each agent's response. Wiring the validator back, and the revision loop that goes with it, is a later change to `agent/graph/graph.py` only.

The three `handle()` functions stay as they are. The coordinator does not pick their tools and does not write the answer the user sees. It decides who is needed, and it rewrites the question into the shape that agent can actually answer. A price, a yield, and a filing line are three different questions even when the user typed one sentence.

## Where things stand

All three single-agent graphs (`fundamental`, `quant`, `macro`) take an optional `as_of` (YYYY-MM-DD) in the input; empty means today. The node clears it on the way out and reports `as_of_used`, so a date typed for one run does not stick to the next run in the same thread (`agent/graph/studio.py`).

Studio is already up on this machine. `langgraph dev` serves `http://127.0.0.1:2024`. Chrome opens `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`. `.env` holds `OPENAI_API_KEY` and `LANGSMITH_API_KEY` and stays gitignored. `.env.example` has an empty `LANGSMITH_API_KEY` line. `.langgraph_api/` is gitignored local server state.

`langgraph.json` exposes four graphs:

```json
{
  "dependencies": ["."],
  "graphs": {
    "fundamental": "./agent/graph/fundamental_graph.py:fundamental_graph",
    "macro": "./agent/graph/macro_graph.py:macro_graph",
    "quant": "./agent/graph/quant_graph.py:quant_graph",
    "pipeline": "./agent/graph/graph.py:graph"
  },
  "env": ".env"
}
```

The Fundamental graph is `__start__` → `fundamental` → `__end__`. The node calls `tickers_for()` from `ask_fundamental.py`, then `handle()` with today's date. A question alone is enough. "Coca-Cola", "JP Morgan", "JPMorgan", and "JPM" resolve. "J.P. Morgan" and a lowercase "jp morgan" do not. A ticker left over from the previous thread is ignored.

The Quant graph is `__start__` → `quant` → `__end__`. Use it to optimize and validate Quant alone. The node calls `tickers_for()` from `ask_quant.py` (same resolver as the coordinator: S&P names, Universe A ETFs, and exact-case Universe v2 symbols such as `Gold` and `WTI`), then `quant.handle()` with today's date. It returns `text`, `rows`, `citations`, and `gaps`. From the CLI: `python ask_quant.py "What is KO's year-to-date return?"`. In Studio, pick **`quant`**, new thread, submit `{"question": "What is the volatility of a 60/40 SPY/TLT portfolio?"}`. Check three things on every run: resolved `tickers`, which tools show up in the answer/`rows`, and that invented numbers are absent.

The Macro graph is `__start__` → `macro` → `__end__`. It passes the question and the run's `as_of` (today when left empty) to `macro.handle()` and returns `text`, `rows`, `citations`, `passages`, `gaps`, and `as_of_used`. In Studio, pick **`macro`** and submit `{"question": "What was the 10-year Treasury yield on 2025-01-15?"}`, or add `"as_of": "2026-11-10"` to replay the evaluation date against that day's vintages. The tools read `data/macro/observations.parquet`; they do not ingest or contact FRED during the run. For each observation they select the vintage available on the requested cut-off and expose its release date in the row and citation evidence.

That node returns `text`, `rows`, and `gaps`. It drops `passages` and `citations`. Retrieval still runs inside `handle()` when the model calls `search_filings`. The hits are in the answer text. They are not a separate Studio field.

The pipeline graph is `__start__` → `coordinator` → the planned subset of `fundamental`, `macro`, and `quant` → `record` → `__end__`. There is no validator node and no edge back to the coordinator. A reply, or an empty plan, goes to `record` and then `__end__`. Agent nodes return plain dicts (`text`, `rows`, `passages`, `citations`, `gaps`) under `results`, keyed by agent name. A new question on the same Studio thread drops the previous question's results, so the new answer does not reprint the previous one. `record` appends the turn to `history`. The next question in that thread can read `history`, until you start a new thread. Open each agent node to read that agent's response for the latest question. There is no combined answer string, because nothing on this graph writes `answer`.

The same route runs outside Studio. `agent/coordinator/` owns the prompt, the resolver, and `route()`. `agent/graph/coordinator.py` only adapts that to pipeline state. From the repo root, `python ask_financial_agent.py` asks for a question, prints which agents were planned, and prints each agent's text, rows, citations, and gaps on its own. A blank line ends the session. Until then the script keeps the thread, so a follow-up can refer to an earlier question, and each printed answer is only the agents for that question. A question can also be passed on the command line, which is a one-question session. The script calls each planned `handle()`. It does not import the validator.

Inside every subagent, the tool loop is `agent/loop.py`, up to eight calls. Studio shows one box per agent. It does not show `get_financials` or `search_filings` as their own nodes.

## The request every agent already shares

`Request` in `agent/contract.py` is `question`, `tickers`, and `as_of`. Each `handle()` turns that into the same three-line user message:

```text
Question: ...
Tickers: KO, PEP        (or "none")
as_of: 2026-11-15       (or "none")
```

The system prompt for that agent is its own `prompt.md`. The coordinator never replaces those prompts.

`as_of` is one date for the whole run. `graph.py` copies `state["as_of"]` onto every `Send`. A task cannot carry its own cut-off unless `Task` gains a field later. For this slice, one date is enough. When the user leaves it out, the coordinator sets it to today and returns that on the state update. Today is on or after every snapshot below, so the tools include the latest stored row.

| Agent | Snapshot | What an omitted `as_of` means inside the tool |
| --- | --- | --- |
| Fundamental | `data/fundamentals/`, facts through filings dated 2026-11-04 | `date.today()` for statement, ratio, section, and search tools. `list_filings` with `None` has no cut-off. |
| Macro | `data/macro/observations.parquet`, extracted 2026-11-12. DFF through 2026-11-11, DGS2/DGS10 through 2026-11-10, CPI and unemployment through 2026-10-01, real GDP through 2026-07-01 | The latest date in the parquet, not today. |
| Quant | `data/quant/prices.parquet`, 90 symbols, 2006-01-02 through 2026-11-11, `source` column `yahoo` because ingest wrote it | The latest price date in the file. The answer path does not call Yahoo. |

Empty `tickers` is fatal for Fundamental and for a Quant position. Both append "No ticker was on the request." and refuse every company or position the model then names. Macro does not read tickers. An empty list there is correct.

## What Fundamental can take

Code: `agent/fundamental/handle.py`, `agent/fundamental/prompt.md`. Name resolution is not inside `handle()`. It is `tickers_for()` in `ask_fundamental.py`, which reads `data/sp500.csv` (503 tickers as of 2026-11-11), not `data/universe.parquet`.

A name counts only when it is capitalized. A symbol counts only in all caps, two to six characters, and not in the blocked list `IT ON ALL NOW ARE SO KEY LOW PM MA DE EG CEO EPS`. `Mastercard` resolves. `MA` does not. Aliases that work: Coke → KO, JP Morgan and JPMorgan → JPM, Google → GOOG, Facebook and Meta → META, Berkshire → BRK-B, J&J → JNJ. These do not resolve: `J.P. Morgan`, `J. P. Morgan`, `Exxon` (the CSV phrase is ExxonMobil), `Costco` alone, `Disney` alone, `Pepsi` alone, `Cisco` alone, lowercase `ko` or `apple`. The coordinator must not invent the ticker when the resolver missed. It asks the user.

Coverage is three different sizes:

- Statement lines and the filing index: 21 companies, 22 tickers. AAPL, AMZN, BA, CAT, COST, CSCO, DIS, GOOG and GOOGL, HD, JNJ, JPM, KO, MSFT, NKE, NVDA, PEP, PFE, PG, UNH, WMT, XOM. `GOOGL` shares Alphabet's CIK with `GOOG`.
- Named 10-K sections (business, risk factors, MD&A) for those 21. A 10-Q section file is not on disk. A quarterly number still exists in the facts, so ask for the line, not the 10-Q prose. JPMorgan's 10-K MD&A on disk is a short pointer, not the discussion. Its risk factors are the real section.
- Embedding search (`search_filings`, `data/fundamentals/embeddings-sample.parquet`, 19,077 chunks): AAPL, AMZN, BA, CAT, COST, CSCO, DE, DIS, GOOG/GOOGL, HD, JNJ, JPM, KO, MSFT, NKE, NVDA, PEP, PFE, PG, UNH, WMT. Exxon and the other fact-only names return no passage. The query is the only text embedded. The chunks are already vectors.

Tools the model may call, and the words that make it call them:

| Tool | Ask for | Arguments that work |
| --- | --- | --- |
| `get_financials` | one statement line | statement `income`, `balance_sheet`, or `cash_flow`. Period `latest-annual`, `latest-quarter`, or `fy2024`, `fy2024q3`. Concept examples: `revenue`, `net_income`, `eps_diluted`, `interest_expense`, `shares_diluted`, `total_debt`, `operating_cash_flow`. `last year` is not a period. The model maps "latest annual" onto `latest-annual` if the question says that. |
| `compute_ratios` | an accounting ratio | `gross_margin`, `operating_margin`, `net_margin`, `revenue_growth`, `current_ratio`, `debt_to_equity`, `interest_coverage`, `roe`, `roa`. No price goes in. Banks often have no gross margin. |
| `get_filing_section` | the whole business, risk factors, or MD&A | form `10-K` or `10-Q`, item `business`, `risk_factors`, `mda`. |
| `search_filings` | a topic inside the prose | ticker plus a short query, for the ten embedded names. A hit is a quote. A number in the quote is not a reported figure unless `get_financials` also returned it. |
| `list_filings` | which 10-K and 10-Q exist | one ticker. |
| `report_gap` | a hole | `price`, `macro_series`, `portfolio_math`, `user_input`, `not_disclosed`. |

A good sub-question names one or two resolved tickers and one line, one ratio, one section, or one topic. "What was KO revenue for the latest annual period?" is the shape. "What was Coca-Cola's revenue last year?" is the user's shape. The coordinator translates it.

Fundamental cannot compute P/E, P/B, market cap, a return, or a Sharpe ratio. For a P/E it should be asked only for diluted EPS. It cannot see FRED, prices, or portfolio weights. It does not forecast. It will not add a company that was not on `tickers`.

## What Macro can take

Code: `agent/macro/handle.py`, `agent/macro/prompt.md`, `agent/macro/catalog.py`. `ask_macro.py` calls `handle(Request(question, (), date.today()))`. Tickers are always empty there. That is the right pattern. Tools have no ticker argument. The prompt says tickers are context only.

The approved catalog includes DFF, DGS2, DGS5, DGS10, SOFR, DFII10, T10YIE, CPIAUCSL, GDPC1, and UNRATE. Oil, VIX, fed-funds futures, core CPI, and the Fed target range remain unsupported. The model is told to `report_gap` `macro_series` rather than swap in a neighbor. Headline CPI is an index. The inflation rate is the year-over-year change of that index. T10YIE is market-implied inflation compensation, not a guaranteed forecast.

| ID | Ask for it as | Frequency |
| --- | --- | --- |
| DFF | effective federal funds rate | daily, a percent level |
| SOFR | secured overnight financing rate | daily, a percent level |
| DGS2 | 2-year Treasury yield | daily, a percent level |
| DGS5 | 5-year Treasury yield | daily, a percent level |
| DGS10 | 10-year Treasury yield | daily, a percent level |
| DFII10 | 10-year real Treasury yield | daily, a percent level |
| T10YIE | 10-year breakeven inflation | daily, market-implied percent |
| CPIAUCSL | CPI, or the inflation rate if you ask for the year-over-year change | monthly index |
| GDPC1 | real GDP, or real GDP growth | quarterly |
| UNRATE | unemployment rate | monthly, a percent level |

Tools:

| Tool | Ask for | What the question must say |
| --- | --- | --- |
| `get_macro_observation` | a level on a date, or the latest level | the series, and the date if it is not "latest". A weekend returns the prior stored print. |
| `macro_change` | a change | `absolute` for rates and unemployment, so the unit is percentage points. `yoy` for CPI inflation or real GDP over a year. `qoq_annualized` only for real GDP versus the prior quarter. Default if the model omits them is `window=1y` and `comparison=absolute`, which is the wrong comparison for CPI. The question has to say year-over-year. |
| `treasury_curve` | is the curve inverted, steepening, or flattening | the only spread is DGS10 minus DGS2. The row is the spread, not a yes or no. Negative means inverted. |
| `report_gap` | a hole | `price`, `macro_series`, `portfolio_math`, `filing`, `user_input`. |

There is no shock argument. "What if rates rise 100bp" is not a macro lookup. Macro can return the current 10-year. It cannot apply the 100bp. It does not forecast.

A good sub-question: "What is the latest 10-year Treasury yield, as a level?" or "What was the year-over-year percent change in CPI?" Tickers: `[]`.

## What Quant can take

Code: `agent/quant/handle.py`, `agent/quant/prompt.md`. Positions and weight keys must be on `request.tickers`, exact case, matching `data/quant/prices.parquet`. A benchmark or a factor may be any symbol in that file and does not have to be on the request. The default benchmark inside `return_stats` is SPY. Do not put SPY on `tickers` unless the user holds SPY. `ko` is not `KO`. `Gold` is the future. `GLD` is the ETF. `CL=F`, `^VIX`, and `SPY US Equity` are not snapshot tickers.

Safe names are the 21 pilot stocks (the same set as the filing facts, without a separate need for both GOOG and GOOGL), the 44 ETFs in `agent/quant/instruments.py` (SPY, QQQ, sector SPDRs, TLT, IEF, SHY, LQD, HYG, GLD, USO, BNO, UNG, and the rest of that file), plus indices, FX spots, and front-month futures listed in `agent/quant/universe_v2.py`. Futures are not roll-adjusted. For a holding-period return, prefer the ETF: WTI → USO, Brent → BNO, Gold → GLD, Corn → CORN. VIX is a factor, not a position.

Tools, and the defaults the question must override when the user meant something else:

| Tool | Required in the question or on `tickers` | Default the model will use if you stay vague |
| --- | --- | --- |
| `get_price` | the position ticker | last close on or before `as_of` |
| `return_stats` | the position tickers. Say `ytd` when the user said "this year" | window `1y`, benchmark SPY, Sharpe with `risk_free=0` |
| `correlation` | at least two position tickers | window `1y` |
| `portfolio_risk` | weights that sum to 1, and those tickers on the request | window `5y`, 95% confidence, 1-day horizon, both historical and Monte Carlo VaR. No equal-weight default. |
| `stress_test` | weights, plus a named scenario, or `custom` dates, or `factor` with a decimal shock | factor beta window `5y`. `shock=-0.2` means −20%, not basis points. |
| `compute_multiple` | ticker, and the filing number already written in the question | none. `value` omitted raises. The model is told to gap `filing` and not invent EPS. |
| `report_gap` | | kinds `filing`, `macro_series`, `user_input` only. A forecast is not a gap. The model is told to say so and stop. |

Named scenarios: `gfc_2008`, `euro_crisis_2011`, `taper_tantrum_2013`, `oil_crash_2014`, `covid_2020`, `rates_2022`. Some newer commodity ETFs have no prices back to 2008. The tool then returns no history for that scenario. Prefer the ETF the user could hold, and do not promise a GFC replay for CORN, SOYB, WEAT, CPER, BNO, or PPLT.

Quant will not invent weights, copy EPS out of a filing, turn 100bp into an equity return, or look up FRED yields. A 60/40 SPY/TLT question works because the prompt already maps that phrase to `{"SPY": 0.6, "TLT": 0.4}`, and both symbols are on `tickers`. "Is my portfolio risky?" has no weights. The coordinator asks the user. It does not assume 60/40. A priced-factor shock to TLT is a bond-price scenario, not a Treasury-yield shock; Quant does not yet estimate security returns from yield changes.

A good sub-question: "What is KO's year-to-date total return, volatility, and Sharpe? Use window ytd. Sharpe uses risk_free 0 unless a rate is in this question." Tickers: `["KO"]`.

A P/E sub-question is only valid on a later round, after Fundamental's diluted EPS is a number the coordinator can paste in: "KO diluted EPS for the latest annual period is 2.35. Compute the P/E from that figure and the latest price. Do not look up the EPS." Tickers: `["KO"]`.

## What one user question becomes

The graph runs every task in the plan at the same time, then stops. A second agent that needs a number from the first cannot be in that same plan. There is no way back on this graph, because the validator is not wired. The table below is one pass: the agents that can answer from the user text alone. A P/E stays on Fundamental for EPS. Quant does not run for it here.

| User question | Round 1 | Why |
| --- | --- | --- |
| "Give me a pasta recipe." | `reply`, no agents | Not finance. |
| "What was Coca-Cola's revenue last year?" | Fundamental only. "What was KO revenue for the latest annual period?" Tickers `["KO"]`. | One filing line. "Last year" is rewritten to `latest-annual` language. |
| "What is KO's return this year?" | Quant only. Say window `ytd`. Tickers `["KO"]`. | "This year" must not fall through to the 1y default. |
| "What is the 10-year Treasury yield?" | Macro only. "Latest 10-year Treasury yield, as a level." Tickers `[]`. | One series. |
| "How much did CPI rise over the last year?" | Macro only. "Year-over-year percent change in CPI." Tickers `[]`. | Forces `yoy`, not the `absolute` default. |
| "Is the Treasury curve inverted?" | Macro only. "Latest 10-year minus 2-year Treasury spread, and say whether it is negative." Tickers `[]`. | The tool returns the spread. |
| "What are Apple's risk factors?" | Fundamental only. Keep the user's words. Tickers `["AAPL"]`. | The user named the section, so Fundamental's own prompt pulls that section. |
| "What does Apple's 10-K say about China?" | Fundamental only. "Search Apple's filing for China." Tickers `["AAPL"]`. | Search coverage includes AAPL. |
| "What was Caterpillar's revenue, and what does the 10-K say about China?" | Fundamental only, one question that asks for both the revenue line and a China search. Tickers `["CAT"]`. | Facts exist. The search will come back empty. Do not also call Quant for "China". |
| "What was KO's revenue, and what is the 10-year yield?" | Fundamental and Macro, two different questions, in one plan. | Neither needs the other's number. |
| "What is the volatility of a 60/40 SPY/TLT portfolio?" | Quant only. Keep the 60/40 phrase. Tickers `["SPY", "TLT"]`. | Weights are in the sentence. |
| "Is my portfolio risky?" | `reply` asking for tickers and weights that sum to 1. | Quant will not choose weights. |
| "What is Apple's P/E?" | Fundamental only. "What was AAPL diluted EPS for the latest annual period?" Tickers `["AAPL"]`. | Quant cannot run until that EPS is a number in its question. This graph does not take a second pass, so the run ends on the EPS. |
| "What happens to a KO position if rates rise 100bp?" | Macro and Fundamental. Macro: latest DGS10 level. Fundamental: KO interest expense for the latest annual period, and any 10-K passage on interest rates. Tickers `["KO"]` on Fundamental and `[]` on Macro. No Quant task. | 100bp is not a price shock. Quant would gap or disguise it as a TLT move. The answer can say the current yield and the filing. It cannot say the P&L. |
| "What if SPY falls 20% and I hold 60/40 SPY/TLT?" | Quant only. Weights 60/40, factor SPY, shock −0.2. Tickers `["SPY", "TLT"]`. | The shock is already a decimal return. |
| "What will SPY be next month?" | `reply`. We do not forecast. Offer the last close only if they ask for history. | No tool predicts a price. |
| "What was J.P. Morgan's revenue?" | `reply` asking them to say JPMorgan or JPM. | The resolver does not map that spelling. Do not guess JPM from memory. |
| "What was Exxon's revenue?" | `reply` asking them to say ExxonMobil or XOM. | Same rule. `ExxonMobil` resolves to XOM. |

The coordinator can still read `feedback` and prior `results` when `revisions` is already above 0. That path is for when the validator is wired later. `GAP_OWNER` in `agent/graph/state.py`: `price` and `portfolio_math` go to Quant, `macro_series` to Macro, `filing` to Fundamental. `user_input`, `not_disclosed`, and `agent_error` have no owner. Nothing in this graph sets `feedback` or increments `revisions`, so Studio never enters that path. `merge_results` still replaces only the agent that runs again, and a new question (`revisions` 0) clears the previous question's results first.

## Coordinator design

### Files, when we build it

| File | What it becomes |
| --- | --- |
| `agent/coordinator/prompt.md` | The system prompt in the next section. The live copy. |
| `agent/coordinator/route.py` | `route()`. Resolves symbols, calls the model once, checks the JSON. Does not call `handle()`. |
| `agent/coordinator/resolve.py` | Symbol resolution before the model runs. Wraps `tickers_for` and adds Quant snapshot symbols. |
| `agent/coordinator/run.py` | `dispatch()`. Calls the planned `handle()` functions and keeps each `Result`. |
| `ask_financial_agent.py` | Interactive script. Prints the plan, then each agent's own output. |
| `agent/graph/coordinator.py` | Studio wrapper. Calls `route()` and clears the previous question's results on a new run. |
| `agent/graph/resolve.py` | Re-exports `agent.coordinator.resolve`. |
| `agent/graph/nodes.py` | Returns plain dicts, including passages and citations, so Studio can save the state. `handle()` stays. |
| `agent/graph/validator.py` | Not called. Left as the placeholder for Sanskriti. Do not edit it on this slice. |
| `agent/graph/graph.py` | `graph = build_graph()` at import. Agents go to `__end__`. No validator node. |
| `langgraph.json` | Adds `"pipeline": "./agent/graph/graph.py:graph"`. |
| `tests/graph/test_coordinator.py` | New. No live model. |

`agent/fundamental/`, `agent/macro/`, `agent/quant/`, and their prompts stay untouched. `PipelineState` fields stay as in `state.py`. The coordinator may also return `as_of` when it was missing. That is a state update, not a new field.

### Resolve symbols in code, then call the model once

The model is bad at exact tickers. `handle()` is strict about them. So `coordinate()` does the lookup before the prompt runs.

1. Read `state["question"]`. If it is empty, return `{"reply": "Ask a finance question."}`.
2. If `as_of` is missing, set it to today's ISO date on the returned state.
3. Run the resolver. It returns resolved pairs `(surface, symbol)` and unresolved capitalized phrases. Sources, in order: `tickers_for()` for S&P names and aliases, then an exact match against the Quant snapshot ticker set (`data/quant/prices.parquet` or the Python lists in `instruments.py` and `universe_v2.py`). Case matters for Quant. `GLD` and `Gold` are different. Do not let the model add a symbol the resolver did not return.
4. Build the user message:

```text
Question: What was Coca-Cola's revenue, and what is the 10-year yield?
as_of: 2026-11-15
Resolved: KO (from "Coca-Cola")
Unresolved: none
Feedback: none
Prior results: none
```

On a revision, `Feedback` is the validator's strings, and `Prior results` is a short digest the code builds from `state["results"]`: agent name, the text, each gap as `kind: name`, and any row the next agent must copy. For a P/E revision the digest includes the `eps_diluted` value and `display` so the model pastes that number into the Quant question. The code does not itself call Quant. The model writes the question. A test checks that the digest contained the number.

5. One chat completion, no tools, JSON only. Use the same `live_model()` path as the other agents, with a response that is parsed as JSON. If the parse fails, return a reply that says the route could not be read, and do not call a subagent.
6. Check the object. `reply` set means return `{"reply": ..., "plan": []}` and the graph stops. Otherwise `plan` is a non-empty list. Each item has `agent` in `fundamental`, `macro`, `quant`, a non-empty `question`, and `tickers` as a list of strings. Drop a task whose agent is unknown. Every ticker must be in the resolved set. Macro tickers must be `[]`. If the plan is empty after those checks, reply that the question could not be routed. Do not fall through to "send it to everyone".

The Fundamental-only Studio graph can keep calling `tickers_for` itself. The pipeline must not. Once the coordinator exists, a ticker on the pipeline input is a hint the resolver may use, not a list that overrides the question. The bug we already hit was a leftover `KO` riding along with a new question. `coordinate()` resolves from the current question every time.

### The system prompt

This is the text in `agent/coordinator/prompt.md`. It is an instruction to the model, not a description of the model.

```text
You are the coordinator for a finance question. You do not answer it. You do not compute a number. You do not pick a subagent's tools. You either ask the user a short clarifying question, refuse a question that is not finance, or write one sub-question per subagent that should run.

The subagents run at the same time. Do not put an agent in the plan if it needs a figure another agent has not returned yet. That figure arrives later, in Prior results. On that later round, call only the agent that can fill the hole.

Reply with JSON only. No markdown. Use exactly this shape:

{"reply": null, "plan": [{"agent": "fundamental", "question": "...", "tickers": ["KO"]}]}

or

{"reply": "Which stocks, and what weights?", "plan": []}

agent is "fundamental", "macro", or "quant". Never invent a symbol. If the company the user named is under Unresolved, set reply to a one-sentence question that asks for the ticker or a spelling you can match, and set plan to []. Do not guess that "J.P. Morgan" is JPM or that "Exxon" is XOM.

Conversation is the rest of this chat, oldest first. It is "none" on the first turn. The Question line is the only message you are routing. Use Conversation for a follow-up such as "that", "the same stock", or "decide for yourself". Do not answer an earlier question again when the latest message asks something else.

Resolved lists symbols named in the latest message. When Resolved is not none, every ticker you copy comes from Resolved and nowhere else. Ignore Earlier. A question about Coke and Pepsi is only about those companies, even if Conversation is full of another company.

Earlier lists symbols from Conversation that are not in the latest message. Use Earlier only when Resolved is none, because the latest message named no company and is continuing the thread. Do not ask the same clarifying question again. You still do not say buy or sell. Ask for facts the agents can look up, such as the latest annual revenue and the year-to-date return.

A question that is not about markets, companies, filings, instruments, portfolios, accounting, or the economy gets a reply that says you only answer finance questions, and an empty plan. A forecast ("what will SPY be next month") gets a reply that says you do not forecast. Do not send a forecast to an agent.

Fundamental reads company filings. Give it only filing work, and only symbols from Resolved. When Resolved is none, use Earlier.

It can return a statement line (revenue, net income, diluted EPS, interest expense, debt, cash, operating cash flow), an accounting ratio (margins, revenue growth, current ratio, debt to equity, interest coverage, ROE, ROA), a 10-K section, or a quoted passage. You do not choose which. Do not name a tool. Do not add "risk factors", "MD&A", or "business section" unless the user said those words. "What are the biggest risks" stays a question about the biggest risks. The fundamental agent decides whether that is a section or a search. Write a statement period as "latest annual period" or "latest quarter". Do not write "last year" as the instruction. One company, or two, per question. Put those tickers on the task.

It cannot return a price, a return, a Sharpe ratio, a P/E, a P/B, a market cap, a weight, a VaR, a yield, CPI, GDP, unemployment, or a forecast. For a P/E question, ask only for diluted EPS. Do not also call Quant on that round.

Search over filing prose is reliable for AAPL, MSFT, AMZN, GOOG, NVDA, JPM, WMT, JNJ, UNH, and KO. Other resolved filers still have statement lines and 10-K sections. Ask for those. Do not promise a passage search for them.

Macro reads the approved economy and rate series from the local FRED snapshot. Its tickers list is always [].

It can return the latest level, or the level on a date, for the effective federal funds rate, the 2-year Treasury yield, the 10-year Treasury yield, the CPI index, real GDP, and the unemployment rate. It can return a change. For the fed funds rate, either Treasury yield, or unemployment, say "change in percentage points". For CPI or real GDP over a year, say "year-over-year percent change". For real GDP versus the prior quarter, say "annualized quarter-over-quarter growth". It can return the 10-year minus 2-year spread. Say that a negative spread is inverted.

It cannot return other series such as oil, VIX, core CPI, and fed-funds futures. It cannot apply "rates rise 100bp" to a security or portfolio, price a stock, or read a filing. If the user wants a rate level and a filing, write two tasks. Do not ask Macro about the company.

Quant reads a local price snapshot. Every position ticker must be on that task's tickers list, copied from Resolved. When Resolved is none, copy them from Earlier. A benchmark or a factor stays off the list unless the user holds it. SPY is the default benchmark inside the return tool. Do not add SPY just for beta.

It can return a last price, a return, volatility, Sharpe, drawdown, beta, a correlation, portfolio volatility, VaR, and CVaR, a historical stress, or a factor shock. Weights that the user already stated stay in the question, including the phrase "60/40 SPY/TLT". "This year" must be written as "window ytd". A one-year window is the default and is wrong for that phrase. A factor shock is a decimal, so "SPY falls 20%" becomes "factor SPY, shock -0.2". Named histories you may pass through: gfc_2008, euro_crisis_2011, taper_tantrum_2013, oil_crash_2014, covid_2020, rates_2022.

It cannot invent weights. "Is my portfolio risky?" with no holdings is a reply that asks for the tickers and the weights. It cannot invent diluted EPS, book value, dividends per share, or shares. A P/E, P/B, dividend yield, or market cap is a Quant task only when Prior results already contains that number. Paste the number into the question and say not to look it up. It cannot turn basis points of yield into a return. Do not send it "rates rise 100bp". It cannot forecast.

When the user asks what a rate move does to a stock and does not give a percent price shock, call Macro for the latest 10-year yield and Fundamental for that company's interest expense and any 10-K comment on rates. Do not call Quant.

On a later round, Feedback lists holes. price and portfolio_math go to Quant. macro_series goes to Macro. filing goes to Fundamental. user_input, not_disclosed, and agent_error go to nobody: set reply to one sentence that says what is still missing, and set plan to []. When you do call an agent, write a new question for that hole only. Copy any number from Prior results that the question needs. Do not repeat an agent whose result is already fine.
```

### How a P/E crosses rounds

Round 1 plan, for "What is Apple's P/E?":

```json
{
  "reply": null,
  "plan": [
    {
      "agent": "fundamental",
      "question": "What was AAPL diluted EPS for the latest annual period?",
      "tickers": ["AAPL"]
    }
  ]
}
```

On this graph that plan runs and the run ends. The EPS is the Fundamental node's result. There is no second pass. The coordinator still accepts a later round if something else sets `revisions` above 0 and leaves the EPS in `results`. A pytest does that by hand, without the validator. The digest includes the EPS row, and the Quant plan looks like this:

```json
{
  "reply": null,
  "plan": [
    {
      "agent": "quant",
      "question": "AAPL diluted EPS for the latest annual period is 6.42. Compute the P/E from that figure and the latest price. Do not look up the EPS.",
      "tickers": ["AAPL"]
    }
  ]
}
```

The number in that example is whatever the digest holds, not a number written into the prompt. Quant's `compute_multiple` reads `value` from the model, and the model reads it from the question. That is why the massaged question repeats the figure.

## Studio, after the code exists

Do these in order. The Fundamental-only graph stays in `langgraph.json` so the one-node demo still opens.

1. Agent nodes return plain dicts: `text`, `rows`, `passages`, `citations`, and `gaps`. A passage is how a China search shows up in Studio. A citation is how a filing accession or a FRED id shows up. Do not edit `validator.py` to read them. Use `typing_extensions.TypedDict` on the state if Studio still warns about `typing.TypedDict` on Python 3.11. Re-run `python -m pytest tests/graph -q`.
2. Add `graph = build_graph()` in `agent/graph/graph.py` and the `pipeline` entry in `langgraph.json`. Restart `langgraph dev`. The server reloads on save, but a new graph id needs a restart if it does not appear in the dropdown.
3. In Studio, pick `pipeline`. Start a new thread. Submit only:

```json
{"question": "What was Coca-Cola's revenue last year?", "revisions": 0}
```

4. Open the coordinator node. The plan should be Fundamental only, ticker KO, and the question should say latest annual period. Macro and Quant should not light up. Open the Fundamental node for the revenue text and rows. There is no validator node, and `answer` stays empty.
5. New thread for each row of the table above. Check three things on every run: which nodes appear, the exact `question` and `tickers` on each task, and that a `reply` run has an empty `results`. Read each agent's response on that agent's node, not from a joined string. The ones that matter most for massaging are the CPI wording (`yoy`, not absolute), the year-to-date wording (`ytd`, not `1y`), the P/E case that does not call Quant, the 100bp case that does not call Quant, and the J.P. Morgan case that replies instead of guessing. A second question on the same thread should not repeat the first agent's text.
6. Safari still needs `langgraph dev --tunnel`. Chrome or Firefox can use the local base URL.

A run is a success when the plan matches the table. The Fundamental answer text can vary. The route cannot.

## Raw code, after Studio looks right

Studio is the picture. The tests are what keep the route from drifting.

`tests/graph/test_coordinator.py` uses a fake model, the same idea as `ScriptedModel` in `agent/loop.py`. No OpenAI call.

- Resolver tests, no model: "Coca-Cola" → KO, "KO" → KO, "JP Morgan" → JPM, "J.P. Morgan" → unresolved, "SPY" → SPY, "Gold" stays Gold and does not become GLD, "ko" does not become KO.
- Parser tests: a reply stops the graph and calls no handler. A plan of one task calls only that handler. A plan of Fundamental plus Macro calls both, with different question strings. An unknown agent is dropped. A ticker that was not resolved is dropped, and an empty plan becomes a reply.
- Prompt snapshot: the user message contains the Resolved line and does not contain a ticker the resolver missed.
- Graph test with fake handlers, copied from the style of `tests/graph/test_graph_skeleton.py`: the scripted coordinator returns the Coca-Cola plan, the fake Fundamental handler records the question and the tickers, and `results` contains only Fundamental. The diagram has no validator node.
- Revision test: seed `results` with an EPS row and `feedback` with the P/E hole. The scripted model returns the Quant plan that contains that EPS number. The Fundamental handler is not called again.
- Refusal test: "Give me a pasta recipe." The handlers are not called.

Then one live command, with `OPENAI_API_KEY` set, after the scripted tests pass:

```bash
python -m agent.graph.graph "What was Coca-Cola's revenue last year?"
```

The printed text should be the Fundamental block only, and the agents line should say fundamental. Run the same command for "What is the 10-year Treasury yield?" and confirm the agents line is macro. Run it for "Give me a pasta recipe." and confirm the reply prints and no agent is listed.

`python -m pytest tests/graph -q` stays the check that does not spend a model call. The live command is the check that the prompt and the real model agree with the table. If they disagree, change the prompt, not `handle()`.

## Still to do

The status list is [coordinator.md](coordinator.md). Two of those items are easy to mistake for finished work:

- Ticker resolution is a first cut. A capitalized name or an all-caps symbol on the latest question resolves. A lowercase name on that question, `J.P. Morgan`, `Exxon`, and a company the user only implies ("it", "the same stock") do not. Identifying those tickers is a later task. The model still must not invent a symbol the resolver missed.
- Thread context is a clipped log of earlier turns, kept until the session ends, and it is not copied into the latest answer. A better session history is a later task.
