# Pre-execution audit (2 Dec 2026)

Branch `feature/comprehensive-evaluation`; main untouched at `a833e81`. No paid run has been made. Each item says how
it was checked, so you can re-check it independently.

| Area | Status | How it was checked | Re-check with |
|---|---|---|---|
| Ground truth | ✅ 17 of 18 expected values equal the agents' tools exactly; the 18th is the explained CPI case | Independent pandas oracle vs tool outputs | `python -m evals.oracle --check` |
| CPI values and periods | ✅ 3.72% = Sep 2026 / Sep 2025 (vintages valid on 2026-11-10); 4.08% = Oct 2026 / Sep 2025 (13 months); Oct 2025 absent from every vintage | Snapshot rows and release dates | `findings/cpi_discrepancy.md` |
| Grading rules | ✅ v2.1 after independent review, before any run; changes logged | Unit, sign, company, metric, period, negation and contradiction checks; strict CPI; factual vs source compliance; adversarial right/wrong answer pairs | `evals/CHANGELOG.md`, `pytest tests/test_grading_adversarial.py` |
| Judge parsing | ✅ strict | Exact schema, JSON booleans, every claim once, quotes verified in the answer; malformed = error, never a pass | `test_judge_strict_*` |
| Trajectory arguments | ✅ | `required_args` per tool (tool defaults applied; date ranges equivalent to a window accepted) | `test_tool_arguments_*` |
| Dry-run isolation | ✅ | meta `dry_run`; paid/dry folders refuse each other; dry judge only on dry folders; report banner | `test_dry_run_and_paid_results_never_mix` |
| Baseline fairness | ✅ with documented differences | Same model, question, as_of, answer rules and policy; B has all 15 tools + the playbook + the specialists' prompts | See notes below |
| Metric formulas | ✅ | pass@k / pass^k reproduce the course example (8 runs, 5 successes); kappa reproduces the course paradox (0.16); averaged per question, never pooled | tests `test_pass_k_course_example`, `test_kappa_matches_course_paradox_example` |
| Token accounting | ✅ | Every paid model call goes through one function that records usage; filing search uses a local embedding model (no API); failed attempts kept in `usage_all_attempts`; judge cost recorded separately as evaluation cost | tests `test_failed_attempts_count_toward_spend`, `test_tool_calls_are_recorded_with_component` |
| Latency | ✅ with caveat | Wall-clock per run; per-node times for the pipeline (parallel agents overlap, so node times sum to more than wall time). Measured under the chosen concurrency, so compare configs at the same `--concurrency` | `nodes` in runs.jsonl |
| Duplicate / unnecessary calls | ⚠️ known, not bugs | Single-specialist question: coordinator + judge + compiler = 3 fixed calls; the judge is skipped when code fails; the compiler re-checks numbers the validator already checked | `findings/architecture_audit.md` |
| Resume safety | ✅ | Finished trials are skipped; failed ones re-run; grading keeps the newest record; a lock refuses a second writer; a folder refuses a different commit or dataset | tests `test_resume_*`, `test_second_writer_is_refused` |
| Concurrency safety | ✅ | Each run's telemetry is isolated (tested with 4 threads); configurations run one at a time because they change process-wide settings | `test_concurrent_runs_keep_their_own_telemetry` |
| Ablation labels | ✅ | C2 = AI judge off only; C5 = ablation of C2 (no revision rounds); C6 = validator bypassed. Pairs: C1–C2 judge, C2–C5 revision loop, C5–C6 checks, C1–C6 whole validator | `evals/configs.py` `ABLATION_PAIRS` |
| Budget controls | ✅ | Shared `evals/budget.py` on run, judge, validator, bias; per command and cumulative (ledger); overshoot ≤ concurrency × one run (run) or calls (others); usage-less calls counted separately; dollar caps refused until prices are filled | `test_budget_*`, `test_token_budget_stops_new_runs`, `test_judge_dir_stops_at_budget` |
| Cost accounting | ✅ | Spend = all attempts + superseded records, all items; cost/success on actual spend; answer vs user latency; conditional vs end-to-end success | `test_cost_counts_failed_and_superseded_spend`, `test_end_to_end_*` |

## Baseline fairness notes

- A (standalone) is told it has no data and may say it cannot verify, so it isn't forced to hallucinate.
- B gets the union of the specialists' tools, their prompts and the coordinator's playbook, plus 24 tool steps
  (3 × a specialist's 8). B may query any ticker in the data. C's coordinator resolves names to tickers first.
  B's combined prompt is new text: a possible confounder, stated in every report.
- C's compiler has its own style rules (direct answer first, under 200 words, citations); A and B get the same
  rules in `ANSWER_RULES`.
- Every system answers the same question text with the same as_of date. No system sees ground truth.

## Expected paid calls (tokens and dollars are measured by the pilot, not assumed)

| Command | Runs / items | Model calls (approx.) |
|---|---|---|
| pilot (7 items x A, B, C1 x 1) | 21 runs | ~90 |
| prelim-p1 (11 items x A, B, C1 x 3) | 99 runs | ~400 |
| specialists-x1 (14 x S, A x 1) | 28 runs | ~60 |
| judge J5 on pilot + prelim-p1 + specialists-x1 | 6 + 18 + 2 answers | ~26 |
| later: full prelim A, B, C1 x 3 | 297 runs | ~1,200 |
| validator --mode ai and combined, 3 repeats | 216 cases | ~220 |
| bias probes J0/J3/J4/J5 x 3 | 168 judgments | 168 |
| bias position + consistency + regrade J0/J3/J4 | ~360 judgments | ~360 |

Fill `evals/prices.yaml` before the pilot so the projection prints dollars. Use `--max-tokens` on every large run.

## Open caveats to keep in mind when reading results

- 11 base questions → wide confidence intervals; treat prelim results as directional.
- One model family for agents, judge and validator until a second key exists (self-preference not testable).
- Judged results (B03, B09, SF5) stay provisional until two annotators label the calibration sheet.
- Coordinator prompt line 35 is stale (10 companies for filing search); results reflect the system as it is.
