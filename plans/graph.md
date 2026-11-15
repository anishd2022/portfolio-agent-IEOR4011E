# Pipeline graph (LangGraph)

Last updated 15 Nov 2026. Framework decided at the 13 Nov catch-up: LangGraph, with the three
existing Python subagents as nodes. LangFlow stays a fallback.

## The flow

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

Regenerate the drawing from code with `python -m agent.graph.graph --draw`.

- The coordinator sends a sub-question only to the agents the question needs. They run in parallel.
- Each agent node calls that agent's existing `handle()` (`agent/graph/nodes.py`). Nothing in
  `agent/fundamental`, `agent/macro`, or `agent/quant` changes.
- If an agent raises an error, its node returns a Result with an `agent_error` gap, so the others
  still answer.

## The shared state (`agent/graph/state.py`)

The agreement between the pieces. Change a field only after the team agrees.

| Field | Written by | Read by | Holds |
| --- | --- | --- | --- |
| `question`, `as_of`, `tickers` | user | everyone | the question, data cut-off date, optional ticker hint |
| `plan` | coordinator | agent nodes | list of `{agent, question, tickers}` |
| `reply` | coordinator | graph (ends the run) | a refusal or a clarifying question |
| `results` | agent nodes | validator | each agent's `Result`, keyed by agent name; a re-run replaces only that agent's entry |
| `feedback` | validator | coordinator | gaps to fill on the next round |
| `revisions` | validator | validator, router | rounds so far; cap `MAX_REVISIONS = 2` |
| `answer`, `answer_rows`, `citations` | validator | user, later the dashboard | final text plus the data and sources behind it |

`GAP_OWNER` in `state.py` maps each gap kind to the agent that can fill it
(`price`, `portfolio_math` -> quant; `macro_series` -> macro; `filing` -> fundamental;
`user_input`, `not_disclosed`, `agent_error` -> nobody, say so in the answer).

## Signatures

```python
coordinate(state) -> {"plan": [Task, ...]}              # or {"reply": "..."}
validate(state)   -> {"answer": ..., "answer_rows": [...], "citations": [...]}
                  # or {"feedback": [...], "revisions": n + 1}
```

## Who owns which file

| Person | Files | Branch |
| --- | --- | --- |
| Sanskriti | `state.py`, `graph.py`, `nodes.py`, `validator.py`, `tests/graph/test_validator.py`, `plans/validator.md` | `langgraph-skeleton`, then `validator` |
| Anish | `coordinator.py`, `coordinator_prompt.md`, `tests/graph/test_coordinator.py`, `plans/coordinator.md` | `coordinator` |
| Mo | `agent/quant/` only; the graph calls `quant.handle()` as it is | his own branches |

`coordinator.py` and `validator.py` are placeholders on this branch: the coordinator sends the
whole question to all three agents, and the validator joins their texts. Each owner replaces
their file without changing the signature.

## Run it

```bash
python -m pytest tests/graph -q                                   # wiring tests, no model calls
python -m agent.graph.graph "What was Coca-Cola's revenue?" --tickers KO   # needs OPENAI_API_KEY in .env
```

## Open items

- Quant reads live Yahoo prices. Evaluation runs need a frozen snapshot so scores reproduce.
- One ticker list for routing: Fundamental covers 22 companies; Quant uses Universe v2.
- Keep `answer_rows` and `citations` in the final state so the dashboard can draw from them later.
