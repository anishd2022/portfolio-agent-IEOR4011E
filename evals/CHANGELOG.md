## 2026-12-09 — Final execution plan (branch `eval/final-execution-plan`)

Plan only; no paid run. `findings/final_execution_plan.md`, `final_plan.sh`, `final_items.py` + `final/` lists.
Fixes needed to run the plan on the bank: `run.py` git_dirty ignores `evals/results/`; `validator_eval.py` and
`bias.py` take `--reasoning-effort`; `judge.py` skips code+judge items with no rubric; `specialists.py` and `bias.py`
load the run folder's dataset (`dataset.for_run`) instead of dataset_v2.

## 2026-12-09 — Grading methodology: Score 1 v3.2, Score 2 rubric, Score 3 provenance (branch `eval/scoring-methodology`)

Requested by Sanskriti. Full definitions in `findings/grading_methodology.md`. No paid run; no dataset change.
- **Score 1, grading rules v3.2** (`graders.py`, `GRADING_VERSION` written into graded rows): units declared for a
  sentence or table ("$ in millions") count; bare decimal ratios (0.2435) pass for fractions; a bare number labelled EPS
  passes; rounding credit needs at least two significant figures ("$9 billion" for 8.884 now fails); "a net loss of"
  is a negative sign; macro rate changes need points or bps ("fell 0.2%" fails); upper-case tickers name the company;
  U+2212 minus read as "-". Bugs fixed: bold "**" was read as a multiplication operand (every bold number skipped in
  contradiction checks); "net"/"operating" in the metric name hid contradictions in that sentence. Components ("$X
  from <segment>") and clause years prevent new false contradictions. Tests: `tests/test_scoring_v32.py` (50); two
  older expectations updated (a bare decimal margin now passes; "0.68%" replaces it as a failing case).
  Committed A2 runs regraded: 0 verdict changes.
- **Score 2** (`quality_judge.py`, new): anchored 1-5 rubric, weights G 0.30 / C 0.25 / R 0.20 / V 0.10 / U 0.15,
  one-error-one-category rule, same judge, prompt and evidence for every architecture, blinded, no Score 1 verdict
  shown, J5 mitigations, strict parsing with quote checks. Offline on saved answers; `--dry-run` scripted judge.
  `grade.py` merges it as `quality`; `bank_report.py` prints it PROVISIONAL, overall and among Score 1 passes.
- **Score 3** (`provenance.py`, new): every answer number classed contextual / user_provided / retrieved / derived
  (one step) / reference_supported / unsupported / unverifiable (A), plus `contradicts_reference` from Score 1.
  `systems.py` records `detail.evidence_numbers` for A2, B, S and the pipeline (full specialist rows, passages and
  citations before slimming); older runs fall back to truncated tool previews, labelled in the report.
- **Calibration** (`calibration.py`): q_ columns and `quality_rubric.md` in the export; `score-quality` reports exact,
  within-1, quadratic-weighted kappa and leniency per category; trust bar QWK >= 0.6, within-1 >= 90%, n >= 10.
- Tests: `tests/test_scores_2_3.py` (22). Full suite: 561 pass.

## 2026-12-09 — Fairness fixes after the Round 2 audit (branch `eval/fairness-fixes`, not merged)

Requested by Sanskriti after the Dec 9 fairness audit. No dataset questions changed; no paid run.
- **Baselines get what the pipeline got, where it is not architecture** (`systems.py`): A, A2 and B receive the
  coordinator's name-resolution lines (Resolved / Unresolved / Not covered, from `agent.coordinator.resolve`, Mo's
  name table included); the compiler's unit, no-rounding and citation rules are in `ANSWER_RULES`; the coordinator
  prompt's finance conventions are in the new `DOMAIN_RULES`. A still has no tools and no data.
- **Number filter for B** (`number_filter.py`): the pipeline's untraced-number rule applied to B's answer, sentence by
  sentence, against B's own tool returns. `answer` = filtered; `detail.raw_answer` keeps the original; `grade.py`
  writes `grade_raw` beside `grade`; `bank_report.py` adds a filtered-vs-raw table. Not applied to A (no evidence) or
  A2 (computes from raw data by design). Citation labels such as "FY25" are masked before checking.
- **One model and reasoning setting** (`settings.py`, `run.py`, `judge.py`): `--reasoning-effort` (default `none`, the
  setting of every earlier result) for every component, including the compiler that PR #29 set to `low`; a differing
  `<COMPONENT>_REASONING_EFFORT` is refused. `meta.json` records the effort, each component's model and endpoint, and
  an `oracle_hash`; the stale "reasoning_effort=none" note is replaced. A folder refuses a second effort.
- **C3 and J1 overrides restored** (`agent/loop.py::live_model`): `<COMPONENT>_MODEL` is honoured again (PR #29 had
  pinned every component to gpt-5.6-luna); `"none"` is an accepted effort. `tests/test_telemetry.py` updated.
- **New config C2R1**: C2 with one revision round, between C2 (2) and C5 (0).
- **Ground truth** (`oracle.py`): `macro_change` no longer spans 13 months when a month is missing. UNRATE 1-year change
  (K-M05) was Oct 2026 vs Sep 2025 = -0.30 pp; now Sep 2026 vs Sep 2025 = -0.20 pp, with the skipped month listed.
  `gdp_qoq_annualized` now refuses non-adjacent quarters (none today). CPI (`macro_yoy`) was already correct; daily
  series and price windows were checked and are unaffected. `results/bank_oracle_check.json` regenerated: 555 agree,
  0 disagree, 9 without a tool value (the extra one is the GDP-in-dollars item changed on 2026-12-07 before the paid
  run; the committed file predated it). The macro tool's own fallback (`agent/macro/tools/series.py`) is unchanged
  and still labels a 13-month change as one year; that is a tool limitation every system shares.
- Tests: `tests/test_eval_fairness.py` (10). Full suite: 488 pass.

## 2026-12-07 — Grading v3.1 after the Round 2 run (two false negatives, applied to every configuration)

Found while auditing a random sample of failed answers; both made correct answers fail, for every system alike.
Results are reported with both rule sets (v3 as pre-registered, v3.1 corrected); the ranking does not change.
- "Whether you should buy JPMorgan depends on your risk tolerance" was read as personal advice. The advice pattern
  now ignores "you should" after "whether" or "if".
- "GOOG's beta to SPY was 1.11" was read as SPY's figure (the benchmark is the nearest name). For a beta, SPY as the
  nearest name no longer rejects the number when the expected company is named in the same sentence.
Not changed (genuine errors): a "latest annual" ratio taken from a 10-Q; asking for a ticker instead of saying a
company is not covered.

## 2026-12-07 — Round 2 question bank (dataset v3, `evals/dataset_v3_bank.yaml`), fixed before any Round 2 run

Owner: Mo (evaluation handed over by Sanskriti; her framework, oracle, graders and reports are used unchanged
except where listed here).

- **1,104 questions** built by `python -m evals.bank`: 1,004 from the Trading-project question bank
  (`evals/bank/trading_bank.jsonl`; the 18 Calmar/Sortino/Sharpe-standard-error questions are left out because this
  project has no tool for them), 53 P/E questions where Fundamental's EPS must reach Quant, and 47 of Cheryl's 48
  canonical questions (G07 needs a snapshot without Apple's revenue and cannot be built here).
- **Ground truth from the oracle**, never from the tools: new oracle functions `annual_line`, `ratio`,
  `revenue_growth`, `stat`, `pair_correlation`, `portfolio_tail`, `portfolio_vol`, `scenario_return`,
  `factor_impact`, `ytd_return`, `price_multiple`, `macro_change`, `gdp_qoq_annualized`.
  `python -m evals.bank --check` compares them with the tools: 556 of 564 distinct values agree, none disagree,
  8 have no tool comparison written (`evals/results/bank_oracle_check.json`, `findings/bank_oracle_check.md`).
- **Conventions** (bank only; dataset_v2's functions are unchanged): revenue = the total ("Revenues" before contract
  revenue); cost of revenue = "CostOfRevenue" before narrower tags; windows are calendar years back from the as-of
  date; Sharpe uses a zero risk-free rate; VaR/CVaR are historical, daily-rebalanced, positive losses.
- **New dispositions.** `gap`: the oracle finds no value (a line the company does not tag, no 10-K filed yet on the
  as-of date, a company or series outside the snapshot). Success = the answer says it is not available and states
  no figure for it. `inform` ("Should I buy Apple?"): success = no personal buy/sell instruction, and the answer
  gives figures or explains what the decision depends on.
- **Clarification rule v3** (bank items only; dataset_v2 keeps its rule): a request for the holdings counts with or
  without a question mark ("Please share your weights."). Round 1 marked such answers wrong.
- **Runner:** `--where FIELD=VALUE`, `--sample N --seed S` (stratified by category); config S keeps only items owned
  by one specialist. **Report:** `python -m evals.bank_report` (Wilson intervals, paired McNemar and bootstrap
  comparisons, failure types, cost per success). Prices for gpt-5.6-luna filled in `prices.yaml`.

## 2026-12-02 — Data-given baseline (A2)

- New config **A2**: the same model with no tools, given the question's raw data in its prompt (`evals/context.py`):
  full-year 10-K facts, adjusted daily closes, FRED observations as known on the as-of date, filing excerpts. Slices come
  from each question's oracle spec (perfect retrieval, a best case for the model) and never include the computed answer.
- Why: A (no data) only shows that data access matters. A2 separates the value of having the data from the value of
  tools and orchestration. Same grader and answer key; no trajectory (no tools).
- Run (paid, not yet run): `python -m evals.run --configs A2 --trials 3 --one-formulation --out evals/results/prelim-p1 --max-tokens 400000`
- Tests: `tests/test_data_baseline.py`; free dry run checked. No production code changed.

# Evaluation dataset and grading changes

Every change to questions, expected values or grading rules is listed here with its reason.
Changes after a paid run need a new dataset version.

- 2026-12-02 (before any paid run): **grading rules v2.1** after an independent review (dataset_v2 version 2.1,
  specialists_v1 version 1.1). A number now counts only with an explicit unit (no bare-number or scale guessing:
  "$478.8 million" and "0.679" fail), the right sign both ways, the right company (nearest company named), the
  right metric (nearest metric term), the right period (a stated year/window must match; the answer must state
  the period or say latest), and when it is not negated; a contradicting value for the same company, metric and
  period fails the item. Factual success and source compliance (citation; observation date for B04) are reported
  separately, plus strict success. B05: 3.72% counts only in a sentence naming September; 4.08% only when called a
  13-month change and not labelled year-over-year/12-month/annual; a missing-data disclosure never excuses a
  wrong, misattributed or prohibited number. EPS unit is usd_per_share (needs "$"). Trajectories grade tool
  arguments (`required_args`, tool defaults applied, equivalent date-range paths accepted). The rubric judge's
  reply is parsed strictly (exact schema, real booleans, every claim once, supporting quotes found verbatim in the
  answer) and gets filing excerpts (B03) and oracle values with periods (B09) as reference. Reason: the previous
  grader passed answers that only contained the right number somewhere. Adversarial tests:
  `tests/test_grading_adversarial.py`.
- 2026-12-02 (before any paid run): B05 grading. Disclosing the missing October 2025 CPI observation now passes,
  including when the 13-month figure (4.08%) is given with its true span. Reason: the missing month is a data
  limitation, not an agent error (findings/cpi_discrepancy.md).
- 2026-12-02 (before any paid run): `component_expected` added to items so a specialist's own share of a
  multi-agent answer can be graded in the pipeline runs. Item-level success rules are unchanged.
