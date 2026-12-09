# Evaluation report: S

Commit `5dd237a358` · dataset `9d256cfb346b` · model `gpt-5.6-luna` · trials per item: 3 · generated runs: 183

Success is the deterministic task-success label. Headline tables use the **code-graded** items only; rubric items (B03, B09) are shown separately with their code checks only, because their judge and human grading are pending. Missing measurements are shown as n/a, never as 0.
Conditional success counts operational runs only; end-to-end success also counts infrastructure failures (API errors, crashes) as failures. Strict success also requires source compliance (citation and, where the item asks for it, the observation date). Costs count everything spent: failed attempts and superseded runs included, on all items (qualitative ones too).

## Operational completion
| Config | Architecture | Runs | Completed | Rate | Superseded records (spend kept) |
|---|---|---|---|---|---|
| S | One specialist agent given a well-formed request (use with --dataset evals/specialists_v1.yaml) | 183 | 183 | 100.0% | 0 |

## Table A: primary comparison (code-graded items; costs on all items)
Success: conditional (operational runs) with a 95% bootstrap interval over base questions; end-to-end (infrastructure failures count as failures); strict (also source-compliant). Grounded = share of successful answers whose figures also appear in that run's tool outputs (n/a for the standalone LLM). Tokens/query and cost/query: all items, all attempts and superseded runs. Latency: the attempt that answered; user latency: all attempts. Cost/success and tokens/success: actual spend on code-graded items / their successes. pass@5/pass^5 need 5 trials.
| Config | Success (conditional) [95% CI] | Success (end-to-end) | Success (strict) | Source compliance | Numerical accuracy | Wrong-value rate | Grounded successes | pass@3 | pass^3 | pass@5 | pass^5 | Tokens/query | Latency (s) | User latency (s) | Cost/query ($) | Cost/success ($) | Tokens/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S | 67.8% [56.3%, 78.7%] | 67.8% | 41.0% | 30.9% | 63.9% | 24.6% | 100.0% | 72.1% | 62.3% | n/a | n/a | 3,878 | 4.66 | 4.66 | 0.000283 | 0.000418 | 5,723 |

### Actual spend (generation only; judge spend is in judgments.jsonl and the spend ledger)
| Config | Tokens | Cost ($) | Graded runs | Failed runs (spend kept) | Superseded records (spend kept) |
|---|---|---|---|---|---|
| S | 709,623 | 0.0518 | 183 | 0 | 0 |

## pass@k and pass^k by k (code-graded items)
| Config | pass@1 | pass@2 | pass@3 | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|---|---|
| S | 67.8% | 71.0% | 72.1% | 67.8% | 64.5% | 62.3% |

## Table B: incremental value
Gain in task success (conditional, percentage points, 95% bootstrap interval of the paired difference over base questions) and the end-to-end gain. Extra tokens, latency (user latency) and cost per query use all items and all spend. Per-success costs only when the gain is positive. Ablation pairs differ in one component only: C1 vs C2 = AI judge; C2 vs C5 = revision loop (C5 is an ablation of C2, not of C1); C5 vs C6 = single-pass checks; C1 vs C6 = the whole validator.
| Comparison | Isolates | Success gain | End-to-end gain | Token multiplier | Extra tokens | Extra latency (s) | Extra cost ($) | Extra cost per additional success ($) | Status |
|---|---|---|---|---|---|---|---|---|---|

## Table C: task success by query complexity
\* rubric items: code checks only (numbers and companies); judge and human grading pending.
| Complexity | S |
|---|---|
| simple_fact | 60.6% |
| single_domain_calc | 63.1% |
| qualitative * | n/a |
| multi_domain_independent | 100.0% |
| multi_domain_dependent | n/a |
| multi_domain_synthesis * | n/a |
| ambiguous_or_unsupported | 83.3% |

## Computational cost by query complexity (all items, all spend)
Mean per query: tokens · user latency · cost ($; n/a until prices are filled).
| Complexity | S |
|---|---|
| simple_fact | 2,842 tok · 3.26 s · $0.000196 |
| single_domain_calc | 4,395 tok · 4.33 s · $0.000338 |
| qualitative | n/a |
| multi_domain_independent | 5,186 tok · 8.99 s · $0.000368 |
| multi_domain_dependent | n/a |
| multi_domain_synthesis | n/a |
| ambiguous_or_unsupported | 3,664 tok · 7.12 s · $0.000229 |

## Trajectory (tier 2)
Path length = number of tool calls. Efficiency = shortest known valid path / actual path, 0 for failed runs. Tool-use accuracy = share of tool calls that returned without error. Routing applies to the pipeline only.
| Config | Tool calls | Efficiency | Tool-use accuracy | Required tools used | Required arguments right | Redundant calls | Routing recall | Routing precision |
|---|---|---|---|---|---|---|---|---|
| S | 1.27 | 0.61 | 93.4% | 75.4% | 66.7% | 0 | n/a | n/a |

Corrupt successes (right answer without the required tools or with wrong tool arguments): S: 12

## Paraphrase robustness (code-graded items)
| Config | Mean variant success | Mean worst variant | Mean spread | Tasks where all variants always pass |
|---|---|---|---|---|
| S | 67.8% | 67.8% | 0.0% | 62.3% |

## Failure distribution (all items)
| Config | Failures by type |
|---|---|
| S | wrong_or_missing_value: 42, contradictory_values: 11, misattributed_value: 3, invented_figure: 2, incorrect_refusal: 1 |

## Pending (not run yet)
- Table E (offline judge bias impact)
- Table F (bias effect on architectural advantage)
- Table G (bias-specific metrics)
- Table H (runtime validator impact on the validator test set)
- Table Human-judge calibration (kappa, agreement)

Plots: `plots/` (pass@k vs pass^k; success vs tokens, latency and cost; success by complexity; tokens by component; tokens per successful answer). All built from saved files, no API calls.