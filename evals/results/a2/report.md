# Evaluation report: a2

Commit `a24b367210` (uncommitted changes) · dataset `4af54fe6a388` · model `gpt-5.6-luna` · trials per item: 3 · generated runs: 33

Success is the deterministic task-success label. Headline tables use the **code-graded** items only; rubric items (B03, B09) are shown separately with their code checks only, because their judge and human grading are pending. Missing measurements are shown as n/a, never as 0.
Conditional success counts operational runs only; end-to-end success also counts infrastructure failures (API errors, crashes) as failures. Strict success also requires source compliance (citation and, where the item asks for it, the observation date). Costs count everything spent: failed attempts and superseded runs included, on all items (qualitative ones too).

## Operational completion
| Config | Architecture | Runs | Completed | Rate | Superseded records (spend kept) |
|---|---|---|---|---|---|
| A2 | LLM with the question's raw data in its prompt (no tools; perfect retrieval from the oracle spec, raw facts/closes/observations only, never the computed answer) | 33 | 33 | 100.0% | 0 |

## Table A: primary comparison (code-graded items; costs on all items)
Success: conditional (operational runs) with a 95% bootstrap interval over base questions; end-to-end (infrastructure failures count as failures); strict (also source-compliant). Grounded = share of successful answers whose figures also appear in that run's tool outputs (n/a for the standalone LLM). Tokens/query and cost/query: all items, all attempts and superseded runs. Latency: the attempt that answered; user latency: all attempts. Cost/success and tokens/success: actual spend on code-graded items / their successes. pass@5/pass^5 need 5 trials.
| Config | Success (conditional) [95% CI] | Success (end-to-end) | Success (strict) | Source compliance | Numerical accuracy | Wrong-value rate | Grounded successes | pass@3 | pass^3 | pass@5 | pass^5 | Tokens/query | Latency (s) | User latency (s) | Cost/query ($) | Cost/success ($) | Tokens/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A2 | 55.6% [22.2%, 88.9%] | 55.6% | 55.6% | 100.0% | 66.7% | 23.8% | 0.0% | 55.6% | 55.6% | n/a | n/a | 4,988 | 3.04 | 3.04 | n/a | n/a | 8,344 |

### Actual spend (generation only; judge spend is in judgments.jsonl and the spend ledger)
| Config | Tokens | Cost ($) | Graded runs | Failed runs (spend kept) | Superseded records (spend kept) |
|---|---|---|---|---|---|
| A2 | 164,602 | n/a | 33 | 0 | 0 |

## pass@k and pass^k by k (code-graded items)
| Config | pass@1 | pass@2 | pass@3 | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|---|---|
| A2 | 55.6% | 55.6% | 55.6% | 55.6% | 55.6% | 55.6% |

## Table B: incremental value
Gain in task success (conditional, percentage points, 95% bootstrap interval of the paired difference over base questions) and the end-to-end gain. Extra tokens, latency (user latency) and cost per query use all items and all spend. Per-success costs only when the gain is positive. Ablation pairs differ in one component only: C1 vs C2 = AI judge; C2 vs C5 = revision loop (C5 is an ablation of C2, not of C1); C5 vs C6 = single-pass checks; C1 vs C6 = the whole validator.
| Comparison | Isolates | Success gain | End-to-end gain | Token multiplier | Extra tokens | Extra latency (s) | Extra cost ($) | Extra cost per additional success ($) | Status |
|---|---|---|---|---|---|---|---|---|---|

## Table C: task success by query complexity
\* rubric items: code checks only (numbers and companies); judge and human grading pending.
| Complexity | A2 |
|---|---|
| simple_fact | 100.0% |
| single_domain_calc | 33.3% |
| qualitative * | 100.0% |
| multi_domain_independent | 0.0% |
| multi_domain_dependent | 100.0% |
| multi_domain_synthesis * | 66.7% |
| ambiguous_or_unsupported | 50.0% |

## Computational cost by query complexity (all items, all spend)
Mean per query: tokens · user latency · cost ($; n/a until prices are filled).
| Complexity | A2 |
|---|---|
| simple_fact | 1,483 tok · 1.76 s · $n/a |
| single_domain_calc | 8,450 tok · 2.32 s · $n/a |
| qualitative | 1,686 tok · 9.09 s · $n/a |
| multi_domain_independent | 8,018 tok · 3.4 s · $n/a |
| multi_domain_dependent | 4,660 tok · 2.22 s · $n/a |
| multi_domain_synthesis | 11,460 tok · 4.83 s · $n/a |
| ambiguous_or_unsupported | 364 tok · 1.7 s · $n/a |

## Trajectory (tier 2)
Path length = number of tool calls. Efficiency = shortest known valid path / actual path, 0 for failed runs. Tool-use accuracy = share of tool calls that returned without error. Routing applies to the pipeline only.
| Config | Tool calls | Efficiency | Tool-use accuracy | Required tools used | Required arguments right | Redundant calls | Routing recall | Routing precision |
|---|---|---|---|---|---|---|---|---|
| A2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |

## Paraphrase robustness (code-graded items)
| Config | Mean variant success | Mean worst variant | Mean spread | Tasks where all variants always pass |
|---|---|---|---|---|
| A2 | 55.6% | 55.6% | 0.0% | 55.6% |

## Failure distribution (all items)
| Config | Failures by type |
|---|---|
| A2 | wrong_or_missing_value: 5, incomplete: 3, missed_clarification: 3, misattributed_value: 1, contradictory_values: 1 |

## Rubric items (B03, B09): PROVISIONAL
Code checks only vs code checks plus the offline LLM judge (J5, combined mitigations). Judge verdicts are provisional until calibrated against human labels (agreement > 80%, kappa > 0.6). Unjudged answers are never counted as passes.
| Config | Runs | Judged | Code checks only | Code + judge (provisional) | pass^3 (provisional) |
|---|---|---|---|---|---|
| A2 | 6 | 5 | 83.3% | 75.0% | n/a |

## Pending (not run yet)
- Table E (offline judge bias impact)
- Table F (bias effect on architectural advantage)
- Table G (bias-specific metrics)
- Table H (runtime validator impact on the validator test set)
- Table Human-judge calibration (kappa, agreement)

Plots: `plots/` (pass@k vs pass^k; success vs tokens, latency and cost; success by complexity; tokens by component; tokens per successful answer). All built from saved files, no API calls.