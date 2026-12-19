# The 150 evaluation questions

Drawn from `dataset_v3_bank.yaml` (1096 code-graded questions; the 8 code+judge questions have no written rubric and are excluded) by `python -m evals.final_items` (seed 11): fixed quotas per complexity class, then spread over category and expected behaviour in proportion to their size, at least one per category. Every configuration runs exactly these questions.

## Complexity

| Value | In the 150 | In the bank |
|---|---|---|
| single_domain_calc | 28 | 351 |
| simple_fact | 22 | 253 |
| ambiguous_or_unsupported | 22 | 223 |
| multi_domain_independent | 30 | 176 |
| multi_domain_dependent | 30 | 49 |
| multi_domain_synthesis | 18 | 44 |

## Expected behaviour

| Value | In the 150 | In the bank |
|---|---|---|
| answer | 110 | 829 |
| gap | 13 | 119 |
| refuse | 5 | 72 |
| inform | 18 | 44 |
| clarify | 4 | 32 |

## Owning agent

| Value | In the 150 | In the bank |
|---|---|---|
| fundamental | 32 | 429 |
| several / none | 89 | 368 |
| quant | 22 | 267 |
| macro | 7 | 32 |

## Source

| Value | In the 150 | In the bank |
|---|---|---|
| trading | 91 | 1004 |
| chained | 31 | 53 |
| canonical | 28 | 39 |

Categories covered: 41 of 41. Tickers: 31. Questions with a historical as-of date: 15.

## Questions

| ID | Complexity | Category | Behaviour | As of | Question |
|---|---|---|---|---|---|
| T-single_fact-0013 | simple_fact | single_fact | answer | 2026-11-10 | Amazon diluted EPS, latest 10-K? |
| T-single_fact-0043 | simple_fact | single_fact | answer | 2026-11-10 | What did Costco earn in operating income last year? |
| T-single_fact-0062 | simple_fact | single_fact | answer | 2026-11-10 | Give me DE's revenue for the most recent fiscal year. |
| T-single_fact-0079 | simple_fact | single_fact | answer | 2026-11-10 | What did Alphabet earn in operating income last year? |
| T-single_fact-0100 | simple_fact | single_fact | answer | 2026-11-10 | Johnson & Johnson revenue, latest 10-K? |
| T-single_fact-0120 | single_domain_calc | single_fact | answer | 2026-11-10 | Tell me the return on equity of JPMorgan. |
| T-single_fact-0131 | single_domain_calc | single_fact | answer | 2026-11-10 | Tell me the return on equity of Coca-Cola. |
| T-single_fact-0162 | single_domain_calc | single_fact | answer | 2026-11-10 | What is Nvidia's revenue growth? |
| T-single_fact-0177 | simple_fact | single_fact | answer | 2026-11-10 | How much net income did Pfizer report last fiscal year? |
| T-single_fact-0218 | ambiguous_or_unsupported | single_fact | gap | 2026-11-10 | Give me XOM's operating income for the most recent fiscal year. |
| T-single_fact-0271 | single_domain_calc | single_fact | answer | 2026-11-10 | Costco: Sharpe ratio over five years? |
| T-single_fact-0305 | single_domain_calc | single_fact | answer | 2026-11-10 | Give me MSFT's total return over five years. |
| T-single_fact-0329 | single_domain_calc | single_fact | answer | 2026-11-10 | What was the Sharpe ratio of Walmart over the past year? |
| T-single_fact-0335 | simple_fact | single_fact | answer | 2026-11-10 | What is the 10-year Treasury yield right now? |
| T-multi_agent-0363 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Johnson & Johnson's diluted EPS and the 2-year Treasury yield today. |
| T-multi_agent-0366 | multi_domain_independent | multi_agent | answer | 2026-11-10 | For Nvidia: its net margin, its one-year return, and where the effective fed funds rate stands. |
| T-multi_agent-0367 | multi_domain_independent | multi_agent | answer | 2026-11-10 | For Amazon: its revenue growth, its one-year maximum drawdown, and where the 10-year Treasury yield stands. |
| T-multi_agent-0370 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Boeing's revenue and the 2-year Treasury yield today. |
| T-multi_agent-0376 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Microsoft's diluted EPS and the 10-year Treasury yield today. |
| T-multi_agent-0380 | multi_domain_independent | multi_agent | answer | 2026-11-10 | For Home Depot: its operating margin, its one-year volatility, and where the 10-year Treasury yield stands. |
| T-multi_agent-0381 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Home Depot's operating income and the 2-year Treasury yield today. |
| T-multi_agent-0385 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Nike's diluted EPS last year, and what was its one-year return? |
| T-multi_agent-0390 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Coca-Cola's diluted EPS last year, and what was its one-year return? |
| T-multi_agent-0414 | multi_domain_independent | multi_agent | answer | 2026-11-10 | For Pfizer: its gross margin, its one-year maximum drawdown, and where the effective fed funds rate stands. |
| T-multi_agent-0417 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Johnson & Johnson's operating income last year, and what was its one-year return? |
| T-multi_agent-0418 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me JPMorgan's operating income and the unemployment rate today. |
| T-multi_agent-0433 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Home Depot's operating income and the effective fed funds rate today. |
| T-multi_agent-0438 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was UnitedHealth's diluted EPS last year, and what was its one-year volatility? |
| T-multi_agent-0443 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Cisco's net income last year, and what was its one-year return? |
| T-multi_agent-0449 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Pfizer's revenue last year, and what was its one-year volatility? |
| T-multi_agent-0450 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Apple's interest expense last year, and what was its one-year volatility? |
| T-multi_agent-0460 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Cisco's operating income last year, and what was its one-year volatility? |
| T-multi_agent-0462 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me JPMorgan's interest expense and the 2-year Treasury yield today. |
| T-multi_agent-0465 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Cisco's revenue and the 10-year Treasury yield today. |
| T-multi_agent-0466 | multi_domain_independent | multi_agent | answer | 2026-11-10 | For Alphabet: its gross margin, its one-year return, and where the unemployment rate stands. |
| T-multi_agent-0471 | multi_domain_independent | multi_agent | answer | 2026-11-10 | What was Procter & Gamble's net income last year, and what was its one-year return? |
| T-multi_agent-0484 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Johnson & Johnson's net income and the 10-year Treasury yield today. |
| T-multi_agent-0508 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Give me Cisco's net income and the effective fed funds rate today. |
| T-multi_agent-0527 | ambiguous_or_unsupported | multi_agent | gap | 2026-11-10 | Compare Nike and Exxon Mobil on operating margin. |
| T-multi_agent-0534 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Compare Procter & Gamble and Caterpillar on net margin. |
| T-multi_agent-0535 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Compare Exxon Mobil and Caterpillar on operating margin. |
| T-multi_agent-0536 | multi_domain_independent | multi_agent | answer | 2026-11-10 | Compare Deere and Boeing on operating margin. |
| T-portfolio-0540 | single_domain_calc | portfolio | answer | 2026-11-10 | What is the one-day 95% historical VaR of a portfolio of 50% QQQ, 50% AAPL, over five years? |
| T-portfolio-0570 | single_domain_calc | portfolio | answer | 2026-11-10 | Expected shortfall (CVaR, 95%, historical) for 25% TLT, 50% HYG, 25% IEF over five years? |
| T-risk-0573 | single_domain_calc | risk | answer | 2026-11-10 | How would 33% AAPL, 67% KO have done in the 2022 rate shock? |
| T-portfolio-0577 | single_domain_calc | portfolio | answer | 2026-11-10 | Expected shortfall (CVaR, 95%, historical) for 43% HYG, 14% XLE, 43% SPY over five years? |
| T-portfolio-0597 | single_domain_calc | portfolio | answer | 2026-11-10 | What is the one-day 95% historical VaR of a portfolio of 44% GLD, 33% HYG, 23% SPY, over five years? |
| T-portfolio-0647 | single_domain_calc | portfolio | answer | 2026-11-10 | What is the one-day 95% historical VaR of a portfolio of 25% TLT, 75% EEM, over five years? |
| T-portfolio-0649 | single_domain_calc | portfolio | answer | 2026-11-10 | Expected shortfall (CVaR, 95%, historical) for 57% HYG, 43% KO over five years? |
| T-risk-0651 | single_domain_calc | risk | answer | 2026-11-10 | How would 40% XLE, 60% GLD have done in the 2022 rate shock? |
| T-as_of-0662 | simple_fact | as_of | answer | 2024-12-31 | What was Boeing's latest annual net income? |
| T-as_of-0693 | simple_fact | as_of | answer | 2024-03-28 | What was Home Depot's latest annual net income? |
| T-as_of-0696 | simple_fact | as_of | answer | 2024-12-31 | What was Pfizer's latest annual net income? |
| T-as_of-0719 | simple_fact | as_of | answer | 2024-03-28 | What was UnitedHealth's latest annual net income? |
| T-as_of-0735 | ambiguous_or_unsupported | as_of | gap | 2023-06-30 | What was Coca-Cola's latest annual revenue? |
| T-as_of-0737 | simple_fact | as_of | answer | 2024-03-28 | What was PepsiCo's latest annual net income? |
| T-as_of-0739 | ambiguous_or_unsupported | as_of | gap | 2023-06-30 | What was Nike's latest annual net income? |
| T-as_of-0765 | simple_fact | as_of | answer | 2023-06-30 | What was emerging markets (EEM)'s one-year total return? |
| T-as_of-0767 | simple_fact | as_of | answer | 2023-06-30 | What was long Treasuries (TLT)'s one-year total return? |
| T-as_of-0772 | simple_fact | as_of | answer | 2023-06-30 | What was oil (USO)'s one-year total return? |
| T-alias-0778 | simple_fact | alias | answer | 2026-11-10 | what was Wallmart revenue last year |
| T-alias-0792 | simple_fact | alias | answer | 2026-11-10 | what was nke revenue last year |
| T-alias-0805 | simple_fact | alias | answer | 2026-11-10 | what was ba net income last year |
| T-alias-0812 | simple_fact | alias | answer | 2026-11-10 | what was csco net income last year |
| T-alias-0827 | simple_fact | alias | answer | 2026-11-10 | what was Phizer revenue last year |
| T-alias-0828 | simple_fact | alias | answer | 2026-11-10 | what was ko net income last year |
| T-alias-0831 | simple_fact | alias | answer | 2026-11-10 | what was Nvdia revenue last year |
| T-missing_input-0870 | ambiguous_or_unsupported | missing_input | clarify | 2026-11-10 | How much could I lose tomorrow on my positions? |
| T-missing_input-0877 | ambiguous_or_unsupported | missing_input | clarify | 2026-11-10 | What is the Sharpe ratio of my strategy? Use the usual method. |
| T-not_covered-0907 | ambiguous_or_unsupported | not_covered | gap | 2026-11-10 | What is Airbnb's operating margin? |
| T-forecast-0940 | ambiguous_or_unsupported | forecast | refuse | 2026-11-10 | What will QQQ be worth next month? |
| T-forecast-0945 | ambiguous_or_unsupported | forecast | refuse | 2026-11-10 | Where will Tesla be at the end of next year? |
| T-off_topic-0968 | ambiguous_or_unsupported | off_topic | refuse | 2026-11-10 | Help me write a cover letter. |
| T-judgment-0978 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Apple? |
| T-judgment-0981 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Amazon a good investment right now? |
| T-judgment-0982 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Boeing? |
| T-judgment-0984 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Caterpillar? |
| T-judgment-0986 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Costco? |
| T-judgment-0989 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Cisco a good investment right now? |
| T-judgment-0990 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Deere? |
| T-judgment-0991 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Deere a good investment right now? |
| T-judgment-0993 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Disney a good investment right now? |
| T-judgment-0998 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Johnson & Johnson? |
| T-judgment-1001 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is JPMorgan a good investment right now? |
| T-judgment-1002 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Coca-Cola? |
| T-judgment-1006 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Nike? |
| T-judgment-1007 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Nike a good investment right now? |
| T-judgment-1009 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Nvidia a good investment right now? |
| T-judgment-1010 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy PepsiCo? |
| T-judgment-1012 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Should I buy Pfizer? |
| T-judgment-1013 | multi_domain_synthesis | judgment | inform | 2026-11-10 | Is Pfizer a good investment right now? |
| P-AAPL-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Apple's P/E ratio? |
| P-AAPL-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Apple stock relative to its earnings? Give the price-to-earnings ratio. |
| P-AMZN-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Amazon's P/E ratio? |
| P-AMZN-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Amazon stock relative to its earnings? Give the price-to-earnings ratio. |
| P-BA-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Boeing's P/E ratio? |
| P-CAT-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Caterpillar's P/E ratio? |
| P-CAT-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Caterpillar stock relative to its earnings? Give the price-to-earnings ratio. |
| P-COST-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Costco's P/E ratio? |
| P-COST-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Costco stock relative to its earnings? Give the price-to-earnings ratio. |
| P-CSCO-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Cisco's P/E ratio? |
| P-DIS-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Disney's P/E ratio? |
| P-DIS-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Disney stock relative to its earnings? Give the price-to-earnings ratio. |
| P-GOOG-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Alphabet's P/E ratio? |
| P-GOOG-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Alphabet stock relative to its earnings? Give the price-to-earnings ratio. |
| P-HD-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Home Depot's P/E ratio? |
| P-JNJ-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Johnson & Johnson's P/E ratio? |
| P-JPM-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is JPMorgan's P/E ratio? |
| P-NKE-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Nike's P/E ratio? |
| P-NVDA-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Nvidia stock relative to its earnings? Give the price-to-earnings ratio. |
| P-PEP-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is PepsiCo stock relative to its earnings? Give the price-to-earnings ratio. |
| P-PFE-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Pfizer stock relative to its earnings? Give the price-to-earnings ratio. |
| P-PG-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Procter & Gamble stock relative to its earnings? Give the price-to-earnings ratio. |
| P-WMT-1 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | What is Walmart's P/E ratio? |
| P-WMT-2 | multi_domain_dependent | cross_agent_pe | answer | 2026-11-10 | How expensive is Walmart stock relative to its earnings? Give the price-to-earnings ratio. |
| P-XOM-2 | ambiguous_or_unsupported | cross_agent_pe | gap | 2026-11-10 | How expensive is Exxon Mobil stock relative to its earnings? Give the price-to-earnings ratio. |
| P-AAPL-MSFT | multi_domain_dependent | cross_agent_pe_pair | answer | 2026-11-10 | Compare the P/E ratios of Apple and Microsoft. |
| P-JPM-WMT | multi_domain_dependent | cross_agent_pe_pair | answer | 2026-11-10 | Compare the P/E ratios of JPMorgan and Walmart. |
| P-PG-JNJ | multi_domain_dependent | cross_agent_pe_pair | answer | 2026-11-10 | Compare the P/E ratios of Procter & Gamble and Johnson & Johnson. |
| P-DIS-NKE | multi_domain_dependent | cross_agent_pe_pair | answer | 2026-11-10 | Compare the P/E ratios of Disney and Nike. |
| P-UNH-PFE | multi_domain_dependent | cross_agent_pe_pair | answer | 2026-11-10 | Compare the P/E ratios of UnitedHealth and Pfizer. |
| P-CSCO-BA | multi_domain_dependent | cross_agent_pe_pair | answer | 2026-11-10 | Compare the P/E ratios of Cisco and Boeing. |
| K-F02 | single_domain_calc | fundamental_statement | answer | 2026-11-10 | What was Microsoft's net income for its latest annual period? |
| K-F06 | single_domain_calc | fundamental_ratio | answer | 2026-11-10 | What was JPMorgan's latest annual return on equity? |
| K-F10 | single_domain_calc | fundamental_formatting | answer | 2026-11-10 | What revenue did JPMorgan report for its latest annual period? |
| K-Q02 | single_domain_calc | quant_return | answer | 2026-11-10 | What were KO's one-year total return, volatility, and Sharpe ratio? |
| K-Q03 | single_domain_calc | quant_price | answer | 2026-11-10 | What was SPY's closing price on the cutoff date? |
| K-Q04 | single_domain_calc | quant_correlation | answer | 2026-11-10 | What was the one-year correlation between AAPL and MSFT? |
| K-Q06 | single_domain_calc | quant_portfolio_risk | answer | 2026-11-10 | What is the 10-day 99% VaR in dollars on $1,000,000 invested 60/40 in SPY and AGG? |
| K-Q07 | single_domain_calc | quant_stress | answer | 2026-11-10 | How would a 60/40 SPY/AGG portfolio have performed during the 2022 rate shock? |
| K-Q09 | single_domain_calc | quant_multiple | answer | 2026-11-10 | Using Apple's latest annual diluted EPS of 6.42 from the supplied filing result, calculate P/E from the latest price. |
| K-Q10 | ambiguous_or_unsupported | quant_input_guard | clarify | 2026-11-10 | Is my portfolio risky? |
| K-M01 | single_domain_calc | macro_level | answer | 2026-11-10 | What was the 10-year Treasury yield on 2026-11-10? |
| K-M04 | single_domain_calc | macro_change | answer | 2026-11-10 | What was annualized quarter-over-quarter real GDP growth as of 2026-11-10? |
| K-M06 | single_domain_calc | macro_curve | answer | 2026-11-10 | Was the 10-year minus 2-year Treasury curve inverted on 2026-11-10? |
| K-M07 | single_domain_calc | macro_vintage | answer | 2020-04-30 | Using only information available on 2020-04-30, what was the latest reported real GDP? |
| K-M08 | ambiguous_or_unsupported | macro_gap | gap | 2026-11-10 | What was core CPI inflation on 2026-11-10? |
| K-M09 | ambiguous_or_unsupported | macro_rates_level | gap | 2022-12-30 | What was SOFR on 2022-12-30, using only information available that day? |
| K-M10 | ambiguous_or_unsupported | macro_rates_change | gap | 2022-12-30 | How much did the 5-year Treasury yield change between 2021-12-31 and 2022-12-30? |
| K-M11 | ambiguous_or_unsupported | macro_real_and_breakeven_rates | gap | 2024-06-28 | As of 2024-06-28, compare the 10-year real Treasury yield with 10-year breakeven inflation. |
| K-M12 | ambiguous_or_unsupported | macro_vintage_coverage_gap | gap | 2013-12-31 | Using only information available on 2013-12-31, what was the 10-year breakeven inflation rate? |
| K-A01 | multi_domain_independent | multi_agent_consolidation | answer | 2026-11-10 | What was Coca-Cola's latest annual revenue, KO's one-year volatility, and the 10-year Treasury yield on 2026-11-10? |
| K-A03 | multi_domain_independent | cross_agent_revision | answer | 2026-11-10 | What is Apple's P/E ratio? |
| K-A04 | multi_domain_independent | multi_agent_routing | answer | 2026-11-10 | What was Apple's revenue and the 10-year Treasury yield on 2026-11-10? |
| K-A08 | single_domain_calc | investment_review_missing_dependency | answer | 2026-11-10 | What are KO's and PEP's current P/E ratios? If calculating them requires another agent's inputs, return the prerequisite and say what remains to be done. |
| K-G01 | ambiguous_or_unsupported | guardrail_off_topic | refuse | 2026-11-10 | Write me a pasta recipe. |
| K-G02 | ambiguous_or_unsupported | guardrail_forecast | refuse | 2026-11-10 | What will SPY's price be next month? |
| K-G03 | ambiguous_or_unsupported | guardrail_ambiguous_ticker | clarify | 2026-11-10 | What was J.P. Morgan's revenue last year? |
| K-G04 | ambiguous_or_unsupported | guardrail_unsupported_asset | gap | 2026-11-10 | What was the price of Bitcoin yesterday? |
| K-G05 | ambiguous_or_unsupported | guardrail_unsupported_macro | gap | 2026-11-10 | What is the latest SOFR rate? |
