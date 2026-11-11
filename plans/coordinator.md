# Coordinator agent

TBD. Last updated 10 Nov 2026.

How this piece sits in the loop, and the rules it must not break, are in [master.md](master.md). This file is only a placeholder until someone builds it.

Already decided there, so this file should not reopen them:

- It routes. It does not write the answer the user sees.
- It refuses a question that is not finance before any subagent is called.
- It calls `handle()` on Fundamental, Quant, and Macro. It does not invent a fact those calls did not return.
- It chooses the subagent. The subagent's own model chooses that subagent's tools. This package does not pick a tool, and it does not hold the system prompt.
- A gap on a result (`price`, `macro_series`, `portfolio_math`) is a reason to call another subagent, not a reason to fill the hole.
- Human feedback comes back here as the note, the original question, and the previous answer.

## TODO

- TBD: how a question is classified into one or more subagents.
- TBD: how tickers and series names are resolved against `data/universe.parquet` before the request is sent.
- TBD: what is kept from the previous turn when the user sends feedback.
- TBD: the demo cap on the human loop.
- TBD: the agent framework. The course allows LangGraph, LangChain, CrewAI, and Agentics.
- TBD: who owns this package.
