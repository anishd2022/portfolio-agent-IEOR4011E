# Validator agent

Last updated 21 Nov 2026. Written on the `validator-node` branch for Sanskriti to review and own.

The loop and the guardrails are in [master.md](master.md); the wiring is in [graph.md](graph.md).
The code is `agent/graph/validator.py`; the tests are `tests/graph/test_validator.py`.

## What it does

It reads the question, the as-of date, the plan, and every subagent result. It runs code checks on
each result, then either sends feedback to the coordinator for one more round or writes the answer.
It never fetches data and never does arithmetic, so the same results always get the same verdict.

| Check | Fails when | Fixable by another round? |
| --- | --- | --- |
| `format` | `text`, `rows`, `passages`, `citations`, `gaps` missing or the wrong type | yes: `recheck <agent>` |
| `empty` | no text and no rows (and not an `agent_error`) | yes: `recheck <agent>` |
| `numbers` | a number in the agent's text is not in its rows, passages or citations, the question, the as-of date, or its task | yes: `recheck <agent>` |
| `citations` | rows came back with no citation | yes: `recheck <agent>` |
| `as_of` | a row's `end`, `date`, `filing_date`, `release_date` or `observation_date` is after the as-of date | yes: `recheck <agent>` |
| `gaps` | a gap whose kind another agent owns (`GAP_OWNER`) | yes: `<kind>: <name>` to the coordinator |
| `gaps` (note) | `user_input`, `not_disclosed`, `agent_error`, or the agent's own data not found | no: said in the answer |
| `warnings` (note) | a row carries data warnings (stale prices, holes, futures roll) | no: passed on to the user |

Number matching uses `agent.loop.unknown_numbers`, so "12.60%" in a row matches "12.6%" in the text.
Years (1990 to 2100) and bare counts up to 12 are ignored; a percent, a dollar amount or basis points
never are. Checked on a real Quant run: a made-up CVaR of 1.84% (the tool said 1.79%) was caught,
and the window, dates, weights and the other figures passed.

## Why feedback goes to the coordinator

Feedback goes back to the coordinator, not straight to the agent. A hole is often for a different
agent than the one that found it: Fundamental returns EPS and reports a `price` gap, and only Quant can
compute the P/E. Some rounds need several agents at once. The coordinator already plans that from
`Feedback` and `Prior results`, so the validator only says what is wrong and the coordinator decides who
fixes it. The coordinator prompt now says what a `recheck <agent>:` item means.

## Rounds and the answer

- At most `MAX_REVISIONS = 2` extra rounds. A coordinator reply on a revision round (for example "the
  weights are still missing") ends the loop, and the validator writes the answer with that note.
- On the last round, a sentence whose number no tool returned is left out, and the answer says how many
  were left out. Anything still missing is listed under "Still missing or unchecked".
- The answer is the agents' own checked text, labelled by agent when there is more than one. With
  `VALIDATOR_COMPOSE=model` the chat model writes one combined answer, which is used only if every
  number in it passes the same check; otherwise the stitched answer stays.
- `validation` in the final state holds every check, per agent and per round, and the verdict
  (`pass`, `answered_with_notes`, `answered_with_failures`). `evals/` reads it for per-step pass rates.

## Still to decide (Sanskriti)

- An AI grader for clarity only, checked against about 30 human-graded answers.
- Whether a cross-agent check is worth adding (for example EPS and a price both present but no P/E).
- How an opinion is labelled in the user-facing text.
- The cap on the human loop after the user sees the answer, shared with the coordinator plan.
