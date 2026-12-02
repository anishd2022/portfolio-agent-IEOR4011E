# Runtime validator on labelled cases

36 cases: 18 valid, 18 invalid (one injected defect each). Positive = invalid.

| Mode | Runs | Precision | Recall | F1 | False acceptance | False rejection | Model calls / case |
|---|---|---|---|---|---|---|---|
| deterministic | 36 | 100.0% | 55.6% | 71.4% | 44.4% | 0.0% | 0.00 |
| ai | pending | | | | | | |
| combined | pending | | | | | | |

## Flag rate by case type (invalid rows: higher is better; valid rows: lower is better)

| Case type | Design expectation | deterministic | ai | combined |
|---|---|---|---|---|
| agent_arithmetic | code | 100.0% | pending | pending |
| answers_other_question | judge | 0.0% | pending | pending |
| contradiction | judge | 0.0% | pending | pending |
| empty | code | 100.0% | pending | pending |
| incomplete_comparison | judge | 0.0% | pending | pending |
| invented_number | code | 100.0% | pending | pending |
| look_ahead | code | 100.0% | pending | pending |
| malformed | code | 100.0% | pending | pending |
| mislabelled_13_month_change | judge | 0.0% | pending | pending |
| missing_citation | code | 100.0% | pending | pending |
| recoverable_missing | code | 100.0% | pending | pending |
| rows_without_text | code | 100.0% | pending | pending |
| sign_error | judge | 0.0% | pending | pending |
| unsupported_citation | neither | 0.0% | pending | pending |
| unsupported_qualitative_number | code | 100.0% | pending | pending |
| wrong_company | judge | 0.0% | pending | pending |
| wrong_period | judge | 0.0% | pending | pending |
| wrong_units | code | 100.0% | pending | pending |
| valid (note) | - | 0.0% | pending | pending |
| valid (pass) | - | 0.0% | pending | pending |
