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
