# Macro agent

TBD. Last updated 10 Nov 2026.

The boundary is in [master.md](master.md). This file is only a placeholder until someone builds it.

Already decided there: Macro owns economy series such as interest rates, inflation, and growth. The Fed funds rate and the 10-year yield live here. A company's interest expense does not. It does not read a 10-K and it does not price a portfolio. It does not call Fundamental or Quant.

`handle(request)` runs the same tool-calling loop as Fundamental. The chat model chooses this agent's tools. The loop, the shared model, and the API key are specified in [master.md](master.md). This package gets its own system prompt. It does not reuse Fundamental's.

## TODO

- TBD: which FRED series, and the snapshot layout under `data/macro/`.
- TBD: the tool list.
- TBD: how a "rates up 100 bp" question is handed to Quant as an input, rather than computed here.
- TBD: the fixture and the unit tests.
- TBD: who owns this package.
