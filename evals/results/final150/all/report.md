# Evaluation report: all

Commit `5dd237a358` · dataset `9d256cfb346b` · model `gpt-5.6-luna` · trials per item: 3 · generated runs: 3600

Success is the deterministic task-success label. Headline tables use the **code-graded** items only; rubric items (B03, B09) are shown separately with their code checks only, because their judge and human grading are pending. Missing measurements are shown as n/a, never as 0.
Conditional success counts operational runs only; end-to-end success also counts infrastructure failures (API errors, crashes) as failures. Strict success also requires source compliance (citation and, where the item asks for it, the observation date). Costs count everything spent: failed attempts and superseded runs included, on all items (qualitative ones too).

## Operational completion
| Config | Architecture | Runs | Completed | Rate | Superseded records (spend kept) |
|---|---|---|---|---|---|
| A | Standalone LLM (no tools, no data) | 450 | 450 | 100.0% | 0 |
| A2 | LLM with the question's raw data in its prompt (no tools; perfect retrieval from the oracle spec, raw facts/closes/observations only, never the computed answer) | 450 | 450 | 100.0% | 0 |
| B | Single tool-enabled agent (all specialist tools, one agent); the pipeline's untraced-number filter applied to its answer, raw answer kept and graded | 450 | 450 | 100.0% | 0 |
| C1 | Multi-agent pipeline as built: validator code checks + AI content judge, up to 2 revision rounds, compiler model | 450 | 450 | 100.0% | 0 |
| C2 | C1 with only the validator's AI content judge off; code checks, revision rounds and compiler kept | 450 | 450 | 100.0% | 0 |
| C2R1 | C2 with at most one revision round (judge off, code checks, compiler kept) | 450 | 450 | 100.0% | 0 |
| C5 | C2 ablation: C2 with no revision rounds (judge off, code checks run once, compiler still drops sentences whose numbers no tool returned). C2 vs C5 = value of the revision loop | 450 | 450 | 100.0% | 0 |
| C6 | C1 with the validator node bypassed (no code checks, no AI judge, no revisions); agents go straight to the compiler, which still drops sentences with untraced numbers. Offline ablation only | 450 | 450 | 100.0% | 0 |

## Table A: primary comparison (code-graded items; costs on all items)
Success: conditional (operational runs) with a 95% bootstrap interval over base questions; end-to-end (infrastructure failures count as failures); strict (also source-compliant). Grounded = share of successful answers whose figures also appear in that run's tool outputs (n/a for the standalone LLM). Tokens/query and cost/query: all items, all attempts and superseded runs. Latency: the attempt that answered; user latency: all attempts. Cost/success and tokens/success: actual spend on code-graded items / their successes. pass@5/pass^5 need 5 trials.
| Config | Success (conditional) [95% CI] | Success (end-to-end) | Success (strict) | Source compliance | Numerical accuracy | Wrong-value rate | Grounded successes | pass@3 | pass^3 | pass@5 | pass^5 | Tokens/query | Latency (s) | User latency (s) | Cost/query ($) | Cost/success ($) | Tokens/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 24.9% [18.2%, 31.8%] | 24.9% | 24.9% | 96.1% | 4.5% | 86.1% | 0.0% | 27.3% | 23.3% | n/a | n/a | 977 | 2.37 | 2.37 | 0.000319 | 0.00128 | 3,927 |
| A2 | 65.3% [58.4%, 72.2%] | 65.3% | 65.3% | 98.9% | 64.0% | 20.3% | 0.0% | 75.3% | 56.7% | n/a | n/a | 6,231 | 2.42 | 2.44 | 0.00134 | 0.00205 | 9,538 |
| B | 77.3% [71.1%, 82.9%] | 77.3% | 77.1% | 96.1% | 78.2% | 10.6% | 98.8% | 84.0% | 68.7% | n/a | n/a | 25,172 | 7.9 | 7.9 | 0.000946 | 0.00122 | 32,549 |
| C1 | 84.4% [79.1%, 89.6%] | 84.4% | 84.4% | 93.6% | 85.1% | 7.0% | 98.9% | 90.0% | 78.0% | n/a | n/a | 14,310 | 12 | 12 | 0.00127 | 0.00151 | 16,946 |
| C2 | 82.9% [77.3%, 87.6%] | 82.9% | 82.9% | 92.2% | 83.8% | 7.9% | 99.3% | 90.7% | 74.0% | n/a | n/a | 12,228 | 10.6 | 10.6 | 0.00102 | 0.00124 | 14,752 |
| C2R1 | 81.8% [76.2%, 87.1%] | 81.8% | 81.8% | 92.9% | 82.4% | 8.8% | 98.9% | 87.3% | 73.3% | n/a | n/a | 11,538 | 9.23 | 9.23 | 0.00096 | 0.00117 | 14,109 |
| C5 | 82.0% [76.2%, 87.1%] | 82.0% | 82.0% | 92.6% | 80.2% | 9.4% | 98.8% | 88.7% | 74.7% | n/a | n/a | 11,634 | 10.1 | 10.1 | 0.000968 | 0.00118 | 14,187 |
| C6 | 82.7% [76.9%, 88.0%] | 82.7% | 82.7% | 93.3% | 81.8% | 10.3% | 98.9% | 88.7% | 76.0% | n/a | n/a | 11,649 | 10.3 | 10.3 | 0.000995 | 0.0012 | 14,091 |

### Actual spend (generation only; judge spend is in judgments.jsonl and the spend ledger)
| Config | Tokens | Cost ($) | Graded runs | Failed runs (spend kept) | Superseded records (spend kept) |
|---|---|---|---|---|---|
| A | 439,780 | 0.143 | 450 | 0 | 0 |
| A2 | 2,804,152 | 0.602 | 450 | 0 | 0 |
| B | 11,327,192 | 0.426 | 450 | 0 | 0 |
| C1 | 6,439,592 | 0.573 | 450 | 0 | 0 |
| C2 | 5,502,668 | 0.461 | 450 | 0 | 0 |
| C2R1 | 5,192,042 | 0.432 | 450 | 0 | 0 |
| C5 | 5,235,128 | 0.436 | 450 | 0 | 0 |
| C6 | 5,241,992 | 0.448 | 450 | 0 | 0 |

## pass@k and pass^k by k (code-graded items)
| Config | pass@1 | pass@2 | pass@3 | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|---|---|
| A | 24.9% | 26.2% | 27.3% | 24.9% | 23.6% | 23.3% |
| A2 | 65.3% | 71.6% | 75.3% | 65.3% | 59.1% | 56.7% |
| B | 77.3% | 82.4% | 84.0% | 77.3% | 72.2% | 68.7% |
| C1 | 84.4% | 88.4% | 90.0% | 84.4% | 80.4% | 78.0% |
| C2 | 82.9% | 88.4% | 90.7% | 82.9% | 77.3% | 74.0% |
| C2R1 | 81.8% | 86.4% | 87.3% | 81.8% | 77.1% | 73.3% |
| C5 | 82.0% | 86.7% | 88.7% | 82.0% | 77.3% | 74.7% |
| C6 | 82.7% | 86.9% | 88.7% | 82.7% | 78.4% | 76.0% |

## Table B: incremental value
Gain in task success (conditional, percentage points, 95% bootstrap interval of the paired difference over base questions) and the end-to-end gain. Extra tokens, latency (user latency) and cost per query use all items and all spend. Per-success costs only when the gain is positive. Ablation pairs differ in one component only: C1 vs C2 = AI judge; C2 vs C5 = revision loop (C5 is an ablation of C2, not of C1); C5 vs C6 = single-pass checks; C1 vs C6 = the whole validator.
| Comparison | Isolates | Success gain | End-to-end gain | Token multiplier | Extra tokens | Extra latency (s) | Extra cost ($) | Extra cost per additional success ($) | Status |
|---|---|---|---|---|---|---|---|---|---|
| B vs A | tools and data | 52.4 pp [44.4, 60.2] | 52.4 pp | 25.8 | 24,194 | 5.53 | 0.000628 | 0.0012 | improvement |
| C1 vs A | multi-agent system vs no tools | 59.6 pp [52.0, 67.3] | 59.6 pp | 14.6 | 13,333 | 9.59 | 0.000954 | 0.0016 | improvement |
| C1 vs B | multi-agent orchestration vs one tool agent | 7.11 pp [2.0, 12.7] | 7.11 pp | 0.569 | -10,861 | 4.06 | 0.000327 | 0.00459 | improvement |
| C1 vs C2 | AI content judge | 1.56 pp [-1.6, 5.1] | 1.56 pp | 1.17 | 2,082 | 1.37 | 0.000249 | 0.016 | improvement |
| C2 vs C5 | revision loop (C5 is an ablation of C2) | 0.889 pp [-2.2, 4.0] | 0.889 pp | 1.05 | 595 | 0.478 | 5.56e-05 | 0.00626 | improvement |
| C2 vs C2R1 | second revision round | 1.11 pp [-2.0, 4.4] | 1.11 pp | 1.06 | 690 | 1.35 | 6.38e-05 | 0.00574 | improvement |
| C2R1 vs C5 | first revision round | -0.222 pp [-3.1, 2.7] | -0.222 pp | 0.992 | -95.7 | -0.875 | -8.19e-06 | n/a | no improvement: per-success ratios not reported |
| C5 vs C6 | single-pass validator checks | -0.667 pp [-3.3, 1.8] | -0.667 pp | 0.999 | -15.3 | -0.152 | -2.71e-05 | n/a | no improvement: per-success ratios not reported |
| C1 vs C6 | whole validator node (checks + judge + revisions) | 1.78 pp [-1.1, 4.9] | 1.78 pp | 1.23 | 2,661 | 1.7 | 0.000277 | 0.0156 | improvement |

## Table C: task success by query complexity
\* rubric items: code checks only (numbers and companies); judge and human grading pending.
| Complexity | A | A2 | B | C1 | C2 | C2R1 | C5 | C6 |
|---|---|---|---|---|---|---|---|---|
| simple_fact | 21.2% | 59.1% | 62.1% | 74.2% | 75.8% | 75.8% | 77.3% | 74.2% |
| single_domain_calc | 1.2% | 36.9% | 81.0% | 85.7% | 76.2% | 77.4% | 75.0% | 72.6% |
| qualitative * | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| multi_domain_independent | 0.0% | 42.2% | 68.9% | 84.4% | 83.3% | 82.2% | 82.2% | 86.7% |
| multi_domain_dependent | 0.0% | 87.8% | 77.8% | 84.4% | 88.9% | 84.4% | 80.0% | 84.4% |
| multi_domain_synthesis * | 100.0% | 100.0% | 100.0% | 90.7% | 92.6% | 85.2% | 94.4% | 90.7% |
| ambiguous_or_unsupported | 65.2% | 80.3% | 80.3% | 87.9% | 81.8% | 86.4% | 87.9% | 89.4% |

## Computational cost by query complexity (all items, all spend)
Mean per query: tokens · user latency · cost ($; n/a until prices are filled).
| Complexity | A | A2 | B | C1 | C2 | C2R1 | C5 | C6 |
|---|---|---|---|---|---|---|---|---|
| simple_fact | 906 tok · 1.69 s · $0.000237 | 5,734 tok · 1.87 s · $0.00119 | 10,854 tok · 3.71 s · $0.000402 | 5,564 tok · 6.71 s · $0.000399 | 5,284 tok · 5.82 s · $0.000332 | 5,279 tok · 5.55 s · $0.000344 | 5,286 tok · 5.61 s · $0.000341 | 5,278 tok · 5.53 s · $0.000357 |
| single_domain_calc | 994 tok · 2.48 s · $0.000332 | 11,220 tok · 2.85 s · $0.00237 | 13,348 tok · 4.48 s · $0.000575 | 11,005 tok · 8.88 s · $0.00104 | 8,881 tok · 6.8 s · $0.000782 | 8,612 tok · 6.77 s · $0.000757 | 8,633 tok · 6.9 s · $0.00075 | 8,899 tok · 6.89 s · $0.000784 |
| qualitative | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| multi_domain_independent | 987 tok · 2.39 s · $0.000328 | 7,695 tok · 2.76 s · $0.00163 | 20,627 tok · 9.01 s · $0.000799 | 13,227 tok · 12.2 s · $0.00113 | 11,993 tok · 10.8 s · $0.000929 | 10,761 tok · 9.54 s · $0.00083 | 10,913 tok · 10.1 s · $0.00086 | 10,987 tok · 10.2 s · $0.000863 |
| multi_domain_dependent | 963 tok · 2.29 s · $0.000302 | 7,499 tok · 2.79 s · $0.0016 | 26,386 tok · 6.96 s · $0.000906 | 15,582 tok · 10.2 s · $0.00113 | 13,780 tok · 9.07 s · $0.000925 | 14,217 tok · 8.94 s · $0.000938 | 14,467 tok · 9.57 s · $0.000961 | 14,206 tok · 9.56 s · $0.000993 |
| multi_domain_synthesis | 1,097 tok · 3.68 s · $0.00047 | 1,011 tok · 2.38 s · $0.000334 | 85,424 tok · 24.2 s · $0.0033 | 35,404 tok · 30 s · $0.00388 | 29,699 tok · 30.1 s · $0.00326 | 28,502 tok · 24.4 s · $0.0031 | 28,472 tok · 29 s · $0.00308 | 28,509 tok · 30.2 s · $0.00317 |
| ambiguous_or_unsupported | 935 tok · 1.9 s · $0.000269 | 928 tok · 1.59 s · $0.000228 | 9,782 tok · 2.86 s · $0.000295 | 9,750 tok · 8.5 s · $0.000706 | 7,343 tok · 6.04 s · $0.000455 | 5,048 tok · 3.63 s · $0.000292 | 5,144 tok · 4.04 s · $0.000302 | 5,140 tok · 4.03 s · $0.000308 |

## Trajectory (tier 2)
Path length = number of tool calls. Efficiency = shortest known valid path / actual path, 0 for failed runs. Tool-use accuracy = share of tool calls that returned without error. Routing applies to the pipeline only.
| Config | Tool calls | Efficiency | Tool-use accuracy | Required tools used | Required arguments right | Redundant calls | Routing recall | Routing precision |
|---|---|---|---|---|---|---|---|---|
| A | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| A2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| B | 2.91 | 0.564 | 95.1% | 92.4% | 94.3% | 0 | n/a | n/a |
| C1 | 3.83 | 0.575 | 97.1% | 92.7% | 89.4% | 0.362 | 94.2% | 84.8% |
| C2 | 3.42 | 0.59 | 97.1% | 91.8% | 89.4% | 0.118 | 93.4% | 84.5% |
| C2R1 | 3.18 | 0.609 | 97.6% | 92.7% | 89.4% | 0.0311 | 94.2% | 85.0% |
| C5 | 3.25 | 0.595 | 97.6% | 92.4% | 89.4% | 0.0333 | 93.9% | 84.8% |
| C6 | 3.24 | 0.605 | 97.5% | 92.7% | 89.4% | 0.0289 | 94.2% | 84.8% |

### Where C1's model calls go (mean per query)
| Component | Model calls | Input tokens | Output tokens | Model seconds |
|---|---|---|---|---|
| compiler | 1.01 | 626 | 134 | 1.82 |
| coordinator | 1.24 | 3,479 | 80 | 1.59 |
| fundamental | 3.93 | 5,704 | 203 | 4.82 |
| macro | 2.49 | 4,095 | 230 | 3.85 |
| quant | 2.79 | 6,871 | 170 | 3.55 |
| validator | 1.26 | 816 | 26.5 | 1.1 |

### Where C2's model calls go (mean per query)
| Component | Model calls | Input tokens | Output tokens | Model seconds |
|---|---|---|---|---|
| compiler | 1.01 | 618 | 134 | 1.83 |
| coordinator | 1.12 | 3,059 | 69.4 | 1.38 |
| fundamental | 3.57 | 5,121 | 187 | 4.43 |
| macro | 2.11 | 3,563 | 213 | 3.45 |
| quant | 2.54 | 6,322 | 154 | 3.2 |

### Where C2R1's model calls go (mean per query)
| Component | Model calls | Input tokens | Output tokens | Model seconds |
|---|---|---|---|---|
| compiler | 1.01 | 604 | 129 | 1.75 |
| coordinator | 1.05 | 2,870 | 64.9 | 1.28 |
| fundamental | 3.14 | 4,487 | 168 | 3.9 |
| macro | 2.12 | 3,563 | 209 | 3.31 |
| quant | 2.54 | 6,263 | 152 | 3.08 |

### Where C5's model calls go (mean per query)
| Component | Model calls | Input tokens | Output tokens | Model seconds |
|---|---|---|---|---|
| compiler | 1.02 | 612 | 131 | 1.8 |
| coordinator | 1.05 | 2,864 | 65.3 | 1.3 |
| fundamental | 3.24 | 4,591 | 172 | 4 |
| macro | 2.12 | 3,556 | 210 | 3.49 |
| quant | 2.56 | 6,310 | 153 | 3.3 |

### Where C6's model calls go (mean per query)
| Component | Model calls | Input tokens | Output tokens | Model seconds |
|---|---|---|---|---|
| compiler | 1.02 | 610 | 133 | 1.84 |
| coordinator | 1.05 | 2,870 | 64.4 | 1.28 |
| fundamental | 3.2 | 4,522 | 168 | 3.97 |
| macro | 2.12 | 3,562 | 210 | 3.41 |
| quant | 2.55 | 6,334 | 156 | 3.25 |

## Paraphrase robustness (code-graded items)
| Config | Mean variant success | Mean worst variant | Mean spread | Tasks where all variants always pass |
|---|---|---|---|---|
| A2 | 65.3% | 65.3% | 0.0% | 56.7% |
| A | 24.9% | 24.9% | 0.0% | 23.3% |
| C2 | 82.9% | 82.9% | 0.0% | 74.0% |
| C6 | 82.7% | 82.7% | 0.0% | 76.0% |
| B | 77.3% | 77.3% | 0.0% | 68.7% |
| C5 | 82.0% | 82.0% | 0.0% | 74.7% |
| C2R1 | 81.8% | 81.8% | 0.0% | 73.3% |
| C1 | 84.4% | 84.4% | 0.0% | 78.0% |

## Failure distribution (all items)
| Config | Failures by type |
|---|---|
| A | wrong_or_missing_value: 284, invented_figure: 23, incorrect_refusal: 20, incomplete: 5, misattributed_value: 4, contradictory_values: 2 |
| A2 | wrong_or_missing_value: 67, contradictory_values: 36, incomplete: 34, missed_gap: 8, invented_figure: 5, misattributed_value: 5, incorrect_refusal: 1 |
| B | wrong_or_missing_value: 35, contradictory_values: 22, incomplete: 18, misattributed_value: 10, invented_figure: 6, incorrect_refusal: 4, missed_gap: 4, missed_clarification: 3 |
| C1 | contradictory_values: 30, wrong_or_missing_value: 23, missing_entity: 4, invented_figure: 4, personal_advice: 4, missed_gap: 4, no_information: 1 |
| C2 | contradictory_values: 27, wrong_or_missing_value: 26, missing_entity: 8, invented_figure: 6, missed_gap: 6, personal_advice: 4 |
| C2R1 | wrong_or_missing_value: 29, contradictory_values: 27, missing_entity: 9, personal_advice: 7, missed_gap: 6, invented_figure: 3, no_information: 1 |
| C5 | wrong_or_missing_value: 31, contradictory_values: 29, missing_entity: 9, missed_gap: 6, invented_figure: 2, personal_advice: 2, no_information: 1, incorrect_refusal: 1 |
| C6 | wrong_or_missing_value: 34, contradictory_values: 28, missed_gap: 5, missing_entity: 4, personal_advice: 4, invented_figure: 2, no_information: 1 |

## Break-even (C1 vs B)
Net expected benefit per query = gain in success probability x value of avoiding one wrong answer - extra generation cost. No single value of a wrong answer is assumed; latency cost is not priced.
| Value of avoiding a wrong answer ($) | Net benefit per query ($) |
|---|---|
| 1 | 0.0708 |
| 10 | 0.711 |
| 100 | 7.11 |
| 1000 | 71.1 |

## Pending (not run yet)
- Table E (offline judge bias impact)
- Table F (bias effect on architectural advantage)
- Table G (bias-specific metrics)
- Table H (runtime validator impact on the validator test set)
- Table Human-judge calibration (kappa, agreement)

Plots: `plots/` (pass@k vs pass^k; success vs tokens, latency and cost; success by complexity; tokens by component; tokens per successful answer). All built from saved files, no API calls.