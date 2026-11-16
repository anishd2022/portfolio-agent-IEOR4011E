# Pipeline graph (LangGraph)

Last updated 15 Nov 2026. Framework decided at the 13 Nov catch-up: LangGraph, with the three
existing Python subagents as nodes. LangFlow stays a fallback.

The coordinator package is [coordinator.md](coordinator.md). Studio setup and the routing table
are [langgraph-studio.md](langgraph-studio.md). The validator is not on the graph that runs today.
`agent/graph/validator.py` is untouched.

## The flow that runs

```mermaid
graph TD;
	__start__([start]) --> coordinator;
	coordinator -.->|plan| fundamental;
	coordinator -.->|plan| macro;
	coordinator -.->|plan| quant;
	coordinator -.->|reply, or no plan| record;
	fundamental --> record;
	macro --> record;
	quant --> record;
	record --> __end__([end]);
```

Regenerate the drawing from code with `python -m agent.graph.graph --draw`.

- The coordinator sends a sub-question only to the agents the question needs. They run in parallel.
- Each agent node calls that agent's existing `handle()` (`agent/graph/nodes.py`) and returns a plain
  dict (`text`, `rows`, `passages`, `citations`, `gaps`). Nothing in `agent/fundamental`,
  `agent/macro`, or `agent/quant` changes.
- If an agent raises an error, its node returns a dict with an `agent_error` gap, so the others
  still answer.
- `record` appends this turn to `history`. A later question on the same thread can read that
  history. The same step does not copy the old `results` forward. A new question clears them
  first, so the previous answer is not joined into the new one.
- A reply, or an empty plan, skips the agents and still passes through `record`.

## Planned, once the validator is wired

Sanskriti owns that change. It is a later edit to `graph.py`, not a change to the three `handle()`
functions. The intended shape is the one below. It is not what `build_graph()` compiles today.

```mermaid
graph TD;
	__start__([start]) --> coordinator;
	coordinator -.->|refuse or ask user| __end__([end]);
	coordinator -.->|plan| fundamental;
	coordinator -.->|plan| macro;
	coordinator -.->|plan| quant;
	fundamental --> validator;
	macro --> validator;
	quant --> validator;
	validator -.->|answer| __end__;
	validator -.->|gap to fill, max 2 rounds| coordinator;
```

## The shared state (`agent/graph/state.py`)

The agreement between the pieces. Change a field only after the team agrees.

| Field | Written by | Read by | Holds |
| --- | --- | --- | --- |
| `question`, `as_of`, `tickers` | user | everyone | the question, data cut-off date, optional ticker hint |
| `plan` | coordinator | agent nodes | list of `{agent, question, tickers}` |
| `reply` | coordinator | graph (ends the agent step) | a refusal or a clarifying question |
| `history` | `record` | coordinator | earlier turns on this thread: question, reply, clipped agent text |
| `results` | agent nodes | coordinator on a revision, later the validator | each agent's dict, keyed by agent name; a re-run replaces only that agent's entry; a new question clears the dict |
| `feedback` | validator, not written today | coordinator | gaps to fill on the next round |
| `revisions` | validator, not written today | validator, router | rounds so far; cap `MAX_REVISIONS = 2` |
| `answer`, `answer_rows`, `citations` | validator, not written today | user, later the dashboard | final text plus the data and sources behind it |

`GAP_OWNER` in `state.py` maps each gap kind to the agent that can fill it
(`price`, `portfolio_math` -> quant; `macro_series` -> macro; `filing` -> fundamental;
`user_input`, `not_disclosed`, `agent_error` -> nobody, say so in the answer).

## Signatures

```python
coordinate(state) -> {"plan": [Task, ...], "as_of": "..."}   # or {"reply": "..."}
validate(state)   -> {"answer": ..., "answer_rows": [...], "citations": [...]}
                  # or {"feedback": [...], "revisions": n + 1}
```

`coordinate` is the real router. `validate` is still the placeholder in `validator.py` and the
graph does not call it. The placeholder's signature stays so it can be wired in later.

## Who owns which file

| Person | Files | Branch |
| --- | --- | --- |
| Anish | `agent/coordinator/`, `ask_financial_agent.py`, `agent/graph/coordinator.py`, `tests/graph/test_coordinator.py`, `plans/coordinator.md`, `plans/langgraph-studio.md` | `coordinator` |
| Sanskriti | `validator.py`, `tests/graph/test_validator.py`, `plans/validator.md`, and wiring the validator back into `graph.py` | `validator` |
| Mo | `agent/quant/` only; the graph calls `quant.handle()` as it is | his own branches |

`state.py`, `graph.py`, and `nodes.py` are the shared wiring. The current graph is the one in
the first diagram. Replacing the placeholder validator should keep `validate`'s signature.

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
- Keep `answer_rows` and `citations` in the final state once the validator writes them, so the dashboard can draw from them later.
- Quant's answer path reads `data/quant/prices.parquet`. It does not call Yahoo while it is answering.
