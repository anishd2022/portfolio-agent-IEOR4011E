# Bank oracle cross-check (2026-12-07)

`python -m evals.bank --check` recomputes every distinct expected value of the Round 2 bank with the agents' own
tools and compares it with the oracle. The oracle stays the reference; a disagreement is investigated, never fixed by
copying the tool.

**First pass: 4 disagreements, all in the oracle's tag choice.**

| Value | Oracle (first pass) | Tool | Cause | Decision |
|---|---|---|---|---|
| CAT gross margin | 99.9% | 33.8% | `CostOfGoodsAndServicesSold` ($49m, a narrow line) was tried before `CostOfRevenue` ($44.8bn) | Bank convention: `CostOfRevenue` first |
| WMT revenue (2026 and 2025 10-Ks) | $706.4bn | $713.2bn | contract revenue vs total revenues (membership income) | Bank convention: total revenues (`Revenues`) first |
| WMT gross margin | 24.2% | 24.9% | follows from revenue | as above |

**Second pass: 556 of 564 agree, 0 disagree.** The 8 without a tool comparison (YTD return, SPY close, portfolio
volatility, factor impact, a supplied-EPS P/E, GDP growth, unemployment change, 10y-2y spread) are covered by
`python -m evals.oracle --check` or are single pandas lines; they are listed in `results/bank_oracle_check.json`.

Note for dataset_v2: its `gross_margin` oracle has the same tag order; it is only used for MSFT and NVDA, where both
tags agree, so no Round 1 result changes.

**Gaps that are data, not bugs** (the right answer says "not available"): DE and XOM have filings but no prices in
the snapshot; JNJ, JPM, PFE, XOM, DE do not tag operating income; several companies do not tag `InterestExpense`;
no 10-K in the snapshot was filed by 2023-06-30 for most companies.
