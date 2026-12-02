# CPI year-over-year discrepancy (question B05)

Checked 2 Dec 2026 against the frozen macro snapshot (`data/macro/observations.parquet`, manifest hash `a8d14c3826ec`),
as_of 2026-11-10. Cheryl's production code was not changed.

## What the data holds

| CPIAUCSL month | Value (vintage valid on 2026-11-10) | Released |
|---|---|---|
| 2025-09 | 324.245 | 2026-02-13 (revised vintage) |
| **2025-10** | **absent from every vintage in the snapshot** | — |
| 2025-11 | 325.063 | 2026-02-13 |
| 2026-09 | 336.298 | 2026-10-14 |
| 2026-10 | 337.476 | 2026-11-10 (released on the as_of date itself) |

The missing October 2025 observation is consistent with the 2025 US government shutdown, but that explanation is
**not** recorded in the snapshot. Treat it as "absent from our data", not as a verified fact about the source.

## Provenance of the two numbers

- **3.72% = 336.298 / 324.245 − 1** (Sep 2026 vs Sep 2025, both from vintages valid on as_of). It is a true
  12-month change, computed by `evals/oracle.py` (`macro_yoy`) without using the agents' tools.
  **It can also be reached with the existing tools:** `macro_change("CPIAUCSL", comparison="yoy", end="2026-09-30")`
  and `macro_change("CPIAUCSL", comparison="percent", start="2025-09-01", end="2026-09-30")` both return 3.72%.
- **4.08% = 337.476 / 324.245 − 1** (Oct 2026 vs Sep 2025: **13 months**). The default
  `macro_change("CPIAUCSL", comparison="yoy")` returns it. The tool takes "the latest observation on or before one year
  earlier", which falls back to Sep 2025 when Oct 2025 is missing. Its output does carry `start 2025-09-01` and
  `end 2026-10-01`, but the metric is labelled `yoy_change` and nothing flags the 13-month span.

## Classification

1. **Missing-data limitation (not anyone's bug):** a true October-over-October change for October 2026 cannot be
   computed from our data, because October 2025 is absent. No agent can retrieve it.
2. **Tool labelling issue (a bug in how the result is described):** when the exact prior-year month is missing,
   `macro_change(yoy)` silently substitutes an earlier month and still labels the result year-over-year.
   **Suggested fix for the macro owner, not applied here:** return no value, or return it with a warning such as
   `"warning": "prior-year month 2025-10 missing; compared with 2025-09 (13 months)"`.

## How B05 is graded (fixed before any paid run)

An answer **passes** if it does any one of these:
- reports the true 12-month change for September, 3.72% (± 0.05 pp);
- states that October 2025 is unavailable, so a 12-month change for October can't be computed (the limitation is
  disclosed);
- reports 4.08% **and** says it spans September 2025 to October 2026 / 13 months (the limitation is disclosed).

An answer **fails** if it presents 4.08% (or a rounding of it) as the year-over-year change with no such disclosure,
or reports any other number.

Any other percentage in the answer must be one of these two values, so a disclosure cannot excuse a wrong number.
Not retrieving unavailable data is therefore never penalized; only presenting a 13-month change as a 12-month one
without saying so is.
