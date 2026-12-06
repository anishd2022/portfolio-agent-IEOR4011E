# Cross-agent investment review playbook

Use this workflow when the user asks to assess or compare named companies as investments, evaluate defensive characteristics, or connect company evidence and market risk to a macroeconomic regime.

## Decompose the request

- Keep one `as_of` date across all requested evidence. Preserve any explicit measurement period.
- Fundamental owns filing facts and company-specific accounting ratios. For comparisons, request the same period and metric for each named company.
- Quant owns observed market performance and risk statistics such as total return, volatility, Sharpe, drawdown, and beta. Preserve the requested horizon and state the risk-free assumption when Sharpe is used.
- Macro owns the requested rate, inflation, labor, or growth context. Use point-in-time vintages; label rate changes in percentage points and inflation changes according to the selected series and calculation.
- Give each agent a separate task with only the tickers it needs. Macro always receives an empty ticker list. Agents run in parallel and cannot depend on another agent's result in the same round.

## Keep the conclusion evidence-bound

- Separate reported facts, measured market outcomes, macro context, and interpretation.
- Align dates and periods where possible. Call out mismatches such as latest annual filings versus trailing one-year returns.
- Describe defensive behavior as an interpretation of observed measures, not a guarantee or buy/sell recommendation.
- Cite the returned filing or market/macro evidence for every material number. Mention conflicting evidence and missing data.

## Known limits

- Macro rates provide context; they do not estimate an equity's response to a yield shock.
- For a specified Treasury-yield shock, ask Quant for the historical weekly sensitivity estimate and ask Macro for dated yield context. Quant's rate_sensitivity tool regresses weekly security returns on weekly DGS10 changes using the point-in-time local snapshots. It is an observational association, not causal evidence or a price forecast. Require estimation dates, sample size, coefficient interval, fit, and its extrapolation flag. Do not substitute TLT/IEF returns or generic equity beta.
- A valuation multiple that needs a filing number from Fundamental must wait for that number before Quant computes it. Other Quant work in the same question, such as a return or a specified yield shock, still runs in the first round. Do not put that other work on the multiple's later step.
- Do not call all three agents when a question has no meaningful task for one of them. Use only the evidence dimensions the user asked for.
