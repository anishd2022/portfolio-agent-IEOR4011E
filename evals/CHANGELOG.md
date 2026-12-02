# Evaluation dataset and grading changes

Every change to questions, expected values or grading rules is listed here with its reason.
Changes after a paid run need a new dataset version.

- 2026-12-02 (before any paid run): B05 grading. Disclosing the missing October 2025 CPI observation now passes,
  including when the 13-month figure (4.08%) is given with its true span. Reason: the missing month is a data
  limitation, not an agent error (findings/cpi_discrepancy.md).
- 2026-12-02 (before any paid run): `component_expected` added to items so a specialist's own share of a
  multi-agent answer can be graded in the pipeline runs. Item-level success rules are unchanged.
