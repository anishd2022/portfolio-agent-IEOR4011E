# Pipeline graph (LangGraph)

Last updated 21 Nov 2026. Framework decided at the 13 Nov catch-up: LangGraph, with the three
existing Python subagents as nodes. LangFlow stays a fallback.

The coordinator package is [coordinator.md](coordinator.md). Studio setup and the routing table
are [langgraph-studio.md](langgraph-studio.md). The validator is on the graph; its checks are in
[validator.md](validator.md).

## The flow that runs

```mermaid
graph TD;
	__start__([start]) --> coordinator;
	coordinator -.->|plan| fundamental;
	coordinator -.->|plan| macro;
	coordinator -.->|plan| quant;
	coordinator -.->|reply on round 1| record;
	coordinator -.->|reply or no plan on a revision round| validator;
	fundamental --> validator;
	macro --> validator;
	quant --> validator;
	validator -.->|feedback, max 2 rounds| coordinator;
	validator -.->|no feedback| compiler;
	compiler --> record;
	record --> __end__([end]);
```

Regenerate the drawing from code with `python -m agent.graph.graph --draw`.

- The coordinator sends a sub-question only to the agents the question needs. They run in parallel.
- Each agent node calls that agent's existing `handle()` (`agent/graph/nodes.py`) and returns a plain
  dict (`text`, `rows`, `passages`, `citations`, `gaps`). Nothing in `agent/fundamental`,
  `agent/macro`, or `agent/quant` changes.
- If an agent raises an error, its node returns a dict with an `agent_error` gap, so the others
  still answer.
- The validator checks every result. A failure another round could fix becomes `feedback`, and the
  run goes back to the **coordinator**, not straight to one agent: a hole can need a different agent
  (EPS from Fundamental, then the P/E from Quant) or several at once, and only the coordinator plans.
  A re-run agent replaces only its own result. The content judge runs only after the code checks pass.
- When `feedback` is empty, the compiler writes the one answer. It does not send work back.
- After `MAX_REVISIONS` (2) the compiler still writes from what is there, and leaves out any sentence
  whose number no tool returned. What is still missing goes in `validation["notes"]`.
- `record` appends this turn to `history` and resets `revisions` and `feedback`, so the next message on a
  Studio thread starts as a new question. A new question clears `results` first.
- A reply on the first round (refusal or clarifying question) skips the agents and the validator.

## The shared state (`agent/graph/state.py`)

The agreement between the pieces. Change a field only after the team agrees.

| Field | Written by | Read by | Holds |
| --- | --- | --- | --- |
| `question`, `as_of`, `tickers` | user | everyone | the question, data cut-off date, optional ticker hint |
| `plan` | coordinator | agent nodes | list of `{agent, question, tickers}` |
| `reply` | coordinator | graph (ends the agent step) | a refusal or a clarifying question |
| `history` | `record` | coordinator | earlier turns on this thread: question, reply, clipped agent text |
| `results` | agent nodes | coordinator on a revision, later the validator | each agent's dict, keyed by agent name; a re-run replaces only that agent's entry; a new question clears the dict |
| `feedback` | validator | coordinator | holes to fill on the next round: a gap kind first, or `recheck <agent>:` |
| `revisions` | validator; reset by `record` | coordinator, validator, router | rounds so far; cap `MAX_REVISIONS = 2` |
| `answer`, `answer_rows`, `citations` | compiler | user, later the dashboard | final text plus the data and sources behind it |
| `validation` | validator, then the compiler | `evals/`, later the dashboard | every check per agent and per round, the verdict, and the answer record |

`GAP_OWNER` in `state.py` maps each gap kind to the agent that can fill it
(`price`, `portfolio_math` -> quant; `macro_series` -> macro; `filing` -> fundamental;
`user_input`, `not_disclosed`, `agent_error` -> nobody, say so in the answer).

## Signatures

```python
coordinate(state) -> {"plan": [Task, ...], "as_of": "..."}   # or {"reply": "..."}
validate(state)   -> {"feedback": [...], "revisions": n + 1}  # or {"feedback": []}
compile(state)    -> {"answer": ..., "answer_rows": [...], "citations": [...]}
```

`coordinate` is the real router. `validate` checks in code, then one content-judge call unless
`VALIDATOR_JUDGE=off`. `compile` writes the answer unless `VALIDATOR_COMPOSE=stitch`.

## Who owns which file

| Person | Files | Branch |
| --- | --- | --- |
| Anish | `agent/coordinator/`, `ask_financial_agent.py`, `agent/graph/coordinator.py`, `tests/graph/test_coordinator.py`, `plans/coordinator.md`, `plans/langgraph-studio.md` | `coordinator` |
| Sanskriti | `validator.py`, `tests/graph/test_validator.py`, `plans/validator.md`, and wiring the validator back into `graph.py` | `validator` |
| Mo | `agent/quant/` only; the graph calls `quant.handle()` as it is | his own branches |

`state.py`, `graph.py`, and `nodes.py` are the shared wiring. The current graph is the one in
the first diagram. The validator was written on the `validator-node` branch for Sanskriti to review and
own; it keeps the planned signature.

## Run it

```bash
python -m pytest tests/graph tests/test_ask_financial_agent.py -q
python ask_financial_agent.py
python ask_quant.py "What is KO's year-to-date return?"
python -m agent.graph.graph "What was Coca-Cola's revenue last year?"
```

The live commands need `OPENAI_API_KEY` in `.env`. The pytest commands do not. Studio is
`langgraph dev`, then pick `pipeline`, `fundamental`, or `quant`. Details are in
[langgraph-studio.md](langgraph-studio.md).

## Open items

- One ticker list for routing, including names the user did not spell as a ticker. Tracked in [coordinator.md](coordinator.md).
- Better session context than the clipped `history` log. Same file.
- Quant's answer path reads `data/quant/prices.parquet`. It does not call Yahoo while it is answering.
