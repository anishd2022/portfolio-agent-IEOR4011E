# Coordinator agent

Last updated 15 Nov 2026. Anish. How this piece sits in the loop is in [master.md](master.md). The routing table, the system prompt, and the Studio walkthrough are in [langgraph-studio.md](langgraph-studio.md).

It routes. It does not write the answer the user sees. The validator is still Sanskriti's file and is not called. Until that exists, each subagent's own text is the output.

## What runs now

`agent/coordinator/` is the package. `route()` resolves symbols, calls the model once with no tools, and returns either a reply or one rewritten question per subagent. `dispatch()` calls the existing `handle()` for each name on the plan. Fundamental, Macro, and Quant are not modified. The coordinator does not pick their tools.

`ask_financial_agent.py` is the script. A blank line ends the session. Until then it keeps the thread and prints only the agents that ran for the latest question. The same route is what Studio runs. `agent/graph/coordinator.py` adapts `route()` to pipeline state. The compiled graph is coordinator, then the planned agents, then `record`, then the end. `record` appends the turn to `history`. A new question clears `results`, so the previous agent's text is not pasted onto the new answer.

A capitalized company name or an all-caps ticker on the latest question resolves: Coca-Cola to KO, JP Morgan to JPM, NVIDIA to NVDA, SPY to SPY, Gold stays Gold. Plain asset words resolve in any case from `data/aliases.csv`: oil to USO, gold to GLD, the S&P 500 to SPY, treasuries to TLT, the euro to FXE. The ETF is the default; a phrase with "futures" (gold futures, oil futures) or the typed Universe v2 symbol (Gold, WTI, Brent) means the front-month future. Multi-word aliases are read first, then typed symbols, then single words, so "heating oil" is HeatOil and never also USO. An alias with no symbol (bitcoin, crypto) is passed to the model as `Not covered`, and the model says the data does not hold it. Risk terms and question words (VaR, CVaR, Monte Carlo, CPI, Compare) are on the skip list and never reach `Unresolved`, and neither do the leftover words of a company already resolved ("Bank" once BAC is found). A lowercase name on the latest question does not. `J.P. Morgan` and `Exxon` stay unresolved, and the model is told to ask rather than guess. A lowercase name is read only from an earlier turn, so `decide for yourself` after `Should I buy nvidia stock?` can still use NVDA. If the latest question names its own companies, those are the only tickers allowed. An earlier company stays in the thread and is not added to that plan.

## Already decided

These come from the master plan. This file should not reopen them.

- It refuses a question that is not finance before any subagent is called.
- It does not invent a fact the subagents did not return.
- It chooses the subagent. That subagent's own model chooses the tools.
- A gap on a result is a reason to call another subagent, not a reason to fill the hole.
- The framework is LangGraph. It wraps the three `handle()` calls. It does not replace them.

## TODO

- Resolve tickers properly, and identify a ticker the user did not spell out. The current resolver is a first cut. It misses a lowercase name on the question that was just asked (`nvidia`, `apple`), dotted spellings (`J.P. Morgan`), and short names (`Exxon` for ExxonMobil). It also cannot tell that "it", "the same stock", or "the chip company" means a ticker from the thread unless that name is already sitting in an earlier question. Implicit names, aliases, and "which company did they mean" belong in one place, before the model runs, and the model still must not invent a symbol the resolver did not return.
- Keep better chat context. The thread currently stores the user question, a coordinator reply, and a clipped copy of each agent's text. That is enough for a short follow-up and enough to stop an old answer being glued onto a new one. It is not a real session. Pronouns, a changed company mid-thread, a clarification that should replace the previous ask, and how much of a long filing answer is worth keeping are all still open. The session should last until the user ends it, and the latest answer should still be only about the latest question.
- Wire the validator when that package exists. The second pass for a P/E (Fundamental returns diluted EPS, then Quant computes the multiple) is specified and covered by a scripted test. The live graph does not loop.
- Human feedback. A note, the original question, and the previous answer should come back here. The shape is decided in the master plan. The session above is not that loop, and there is no demo cap yet.
