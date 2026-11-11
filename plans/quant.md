# Quant agent

TBD. Last updated 10 Nov 2026.

The boundary is in [master.md](master.md). This file is only a placeholder until someone builds it.

Already decided there: Quant owns prices, returns, and the math on them, including Sharpe, volatility, drawdown, beta, covariance, weights, and VaR. It also owns multiples that need a price. It does not read a 10-K. It does not call Fundamental or Macro. A missing filing fact comes back as a gap.

`handle(request)` runs the same tool-calling loop as Fundamental. The chat model chooses this agent's tools. The loop, the shared model, and the API key are specified in [master.md](master.md). This package gets its own system prompt. It does not reuse Fundamental's.

## TODO

- TBD: price source. The course sheet names yfinance, and WRDS has CRSP. Pick one for the snapshot.
- TBD: which oil, gold, and bond instruments, once the universe file is frozen.
- TBD: the tool list.
- TBD: the local snapshot layout under `data/quant/`.
- TBD: the fixture and the unit tests.
- TBD: who owns this package.
