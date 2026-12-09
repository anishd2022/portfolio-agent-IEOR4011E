# Round 2 question bank: results

Folders: evals/results/final150/S. Runs: 183 (code-graded items only). Success = the deterministic task-success label; intervals are Wilson 95%.

## Overall

|  | S |
|---|---|
| all | 67.8% [60.7%–74.1%] n=183 |

## By expected behaviour

| disposition | S |
|---|---|
| answer | 66.7% [59.3%–73.3%] n=171 |
| gap | 83.3% [55.2%–95.3%] n=12 |

## By category

| category | S |
|---|---|
| single_fact | 90.5% [77.9%–96.2%] n=42 |
| as_of | 96.7% [83.3%–99.4%] n=30 |
| multi_agent | 91.7% [74.2%–97.7%] n=24 |
| alias | 0.0% [0.0%–15.5%] n=21 |
| portfolio | 77.8% [54.8%–91.0%] n=18 |
| risk | 0.0% [0.0%–39.0%] n=6 |
| fundamental_statement | 100.0% [43.8%–100.0%] n=3 |
| fundamental_formatting | 100.0% [43.8%–100.0%] n=3 |
| quant_return | 0.0% [0.0%–56.2%] n=3 |
| fundamental_ratio | 100.0% [43.8%–100.0%] n=3 |
| quant_price | 66.7% [20.8%–93.9%] n=3 |
| quant_correlation | 0.0% [0.0%–56.2%] n=3 |
| quant_stress | 0.0% [0.0%–56.2%] n=3 |
| quant_portfolio_risk | 0.0% [0.0%–56.2%] n=3 |
| quant_multiple | 100.0% [43.8%–100.0%] n=3 |
| macro_level | 100.0% [43.8%–100.0%] n=3 |
| macro_change | 100.0% [43.8%–100.0%] n=3 |
| macro_vintage | 0.0% [0.0%–56.2%] n=3 |
| macro_curve | 33.3% [6.1%–79.2%] n=3 |
| investment_review_missing_dependency | 0.0% [0.0%–56.2%] n=3 |

## By source

| source | S |
|---|---|
| trading | 73.0% [65.2%–79.7%] n=141 |
| canonical | 50.0% [35.5%–64.5%] n=42 |

## By owning agent (single-domain items)

| owner | S |
|---|---|
| fundamental | 68.8% [58.9%–77.1%] n=96 |
| quant | 63.6% [51.6%–74.2%] n=66 |
| macro | 76.2% [54.9%–89.4%] n=21 |

## By complexity

| complexity | S |
|---|---|
| single_domain_calc | 63.1% [52.4%–72.6%] n=84 |
| simple_fact | 60.6% [48.5%–71.5%] n=66 |
| multi_domain_independent | 100.0% [84.5%–100.0%] n=21 |
| ambiguous_or_unsupported | 83.3% [55.2%–95.3%] n=12 |

## Score 3: number provenance

Numerical claims exclude contextual and user-provided numbers. Unsupported = not retrieved, not one step derived and not equal to an oracle value, in a run that had evidence. For A (no tools) the same numbers are unverifiable: provenance cannot be checked, which is not the same as wrong; 'Contradicts reference' is the factual-error view from Score 1.

| Config | Answers | Numerical claims | Retrieved | Derived | Oracle-only | Unsupported | Unsupported per claim | Answers with >=1 unsupported | Unverifiable (no evidence) | Contradicts reference | Evidence source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S | 183 | 252 | 249 | 3 | 0 | 0 | 0.0% | 0.0% | 0 | 38 | full tool returns |

## Score 2: answer quality (1-5 rubric) - PROVISIONAL, not yet calibrated against humans

Composite = weighted mean (grounding 0.30, completeness 0.25, reasoning 0.20, relevance 0.10, uncertainty 0.15). 'Among Score 1 passes' restricts to factually correct answers, so a fluent wrong answer cannot raise it.

| Config | Scored | Composite (all) | Composite (Score 1 passes) | grounding | completeness | reasoning | relevance | uncertainty |
|---|---|---|---|---|---|---|---|---|
| S | 161 | 3.78 | 4.40 | 3.16 | 4.00 | 3.93 | 4.68 | 3.87 |

## Cost and latency (all attempts)

| Config | Runs | Tokens/run | Model calls/run | Cost total ($) | Cost per success ($) | Latency mean (s) | p95 (s) |
|---|---|---|---|---|---|---|---|
| S | 183 | 3,878 | 2.3 | 0.05 | 0.0004 | 4.7 | 10.0 |

## Consistency (items run more than once)

| Config | Items | k | pass@1 | pass@k | pass^k |
|---|---|---|---|---|---|
| S | 61 | 3 | 67.2% | 72.1% | 62.3% |

## Why runs failed

- **S**: wrong or missing tool 33, contradictory_values 11, wrong_or_missing_value 10, misattributed_value 3, invented_figure 2
