# Run LangGraph Studio locally

Last updated 15 Nov 2026. How to open the pipeline in the LangGraph UI on a laptop, starting with Fundamental alone, then using that picture to build the coordinator.

The picture in the UI is the pipeline that already exists on `langgraph-skeleton`: a coordinator decides who is needed, those agents run, and a validator either answers or sends the question back. `langgraph dev` can show that graph. It cannot show Fundamental's filing tools as their own boxes, because those run inside one Python loop in `agent/loop.py`. In the UI, Fundamental is a single node that takes a question and returns a `Result`.

The repo is not ready to launch that UI yet. There is no `langgraph.json`, and `build_graph()` in `agent/graph/graph.py` is never assigned to a name the CLI can import.

## What the UI is showing

```text
question
  -> coordinator          refuses, or writes a plan of {agent, question, tickers}
  -> fundamental / macro / quant     only the planned ones, in parallel
  -> validator            answer, or feedback for one more round (cap 2)
```

The coordinator replaces `coordinate()` in `agent/graph/coordinator.py` and keeps that signature. A finance question it cannot route still gets a `reply` and the run ends. A filing question returns a plan with only `fundamental`. A mixed question returns two or three tasks. The graph wiring and the three `handle()` functions stay as they are.

The placeholder coordinator on this branch sends every question to all three agents. The first UI session should not use that, or one Coca-Cola revenue question will also call Macro and Quant.

`coordinate(state)` reads `question`, `tickers`, and, on a later round, `feedback`. It returns either `{"reply": "..."}` or `{"plan": [{"agent", "question", "tickers"}, ...]}`.

## Steps

### 1. Install the CLI in the existing virtualenv

The virtualenv is already Python 3.11, which the CLI requires. From the project root:

```bash
source .venv/bin/activate
pip install -r requirements.txt
pip install -U "langgraph-cli[inmem]"
```

### 2. Put a LangSmith key in `.env`

`.env` is gitignored. A live Fundamental call already needs `OPENAI_API_KEY` in that file. Studio also needs `LANGSMITH_API_KEY`.

Create a free account if you do not have one, then copy a key from [smith.langchain.com/settings](https://smith.langchain.com/settings) into `.env`:

```bash
LANGSMITH_API_KEY=lsv2...
```

Leave the key out of git. Do not put it in `.env.example`.

If the CLI also asks you to create an agent in LangSmith, do that and add the id it gives you. The current Studio setup doc also lists these optional lines:

```bash
LANGSMITH_AGENT_ID="<your-agent-id>"
LANGSMITH_AGENT_ENVIRONMENT="local"
```

### 3. Add a Fundamental-only graph first

Do this before opening the full pipeline. Create `agent/graph/fundamental_graph.py`:

```python
from langgraph.graph import END, START, StateGraph
from typing import TypedDict

from agent.fundamental.handle import handle
from agent.contract import Request

class FundamentalState(TypedDict, total=False):
    question: str
    tickers: list[str]
    as_of: str | None
    text: str
    rows: list[dict]
    gaps: list[dict]

def run_fundamental(state: FundamentalState) -> dict:
    result = handle(Request(state["question"], tuple(state.get("tickers") or ()), state.get("as_of")))
    return {
        "text": result.text,
        "rows": [dict(row) for row in result.rows],
        "gaps": [{"kind": gap.kind, "name": gap.name} for gap in result.gaps],
    }

fundamental_graph = StateGraph(FundamentalState)
fundamental_graph.add_node("fundamental", run_fundamental)
fundamental_graph.add_edge(START, "fundamental")
fundamental_graph.add_edge("fundamental", END)
fundamental_graph = fundamental_graph.compile()
```

Return plain dicts. The local server has to save state between steps, and the `Result` dataclass on the full pipeline is a likely serialization failure once Studio is pointed at that graph.

### 4. Add `langgraph.json` in the project root

```json
{
  "dependencies": ["."],
  "graphs": {
    "fundamental": "./agent/graph/fundamental_graph.py:fundamental_graph"
  },
  "env": ".env"
}
```

The `graphs` value is `path/to/file.py:variable_name`. The variable must be a compiled graph (or a function that returns one). `env` tells the server to load `.env`.

### 5. Start the server

From the project root, in Chrome or Firefox. Safari blocks the local connection.

```bash
langgraph dev
```

The terminal prints:

- API: `http://127.0.0.1:2024`
- Studio UI: `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`
- API docs: `http://127.0.0.1:2024/docs`

Open the Studio link. The graph code stays on the laptop. The browser page talks to that local server. Traces go to LangSmith when `LANGSMITH_API_KEY` is set.

On Safari, stop the server and run:

```bash
langgraph dev --tunnel
```

### 6. Run one Fundamental question

In Studio, pick the `fundamental` graph and submit:

```json
{
  "question": "What was Coca-Cola's revenue last year?",
  "tickers": ["KO"],
  "as_of": "2026-11-01"
}
```

You should see one node, `fundamental`. Open its output for the text, rows, and gaps. That output is the evidence the coordinator will later pass to the validator. A run takes a model call plus local filing reads, so give it a minute.

Filing tools such as `get_financials` and `search_filings` stay inside that one node. They are calls inside `agent/loop.py`, up to eight of them. They do not appear as separate boxes. Read them off the node output: `text`, `rows`, and `gaps`.

### 7. Point Studio at the real pipeline

Once that node behaves, export the skeleton graph. In `agent/graph/graph.py`, under `build_graph`, add a module-level graph the CLI can import:

```python
graph = build_graph()
```

Add it to `langgraph.json`:

```json
{
  "dependencies": ["."],
  "graphs": {
    "fundamental": "./agent/graph/fundamental_graph.py:fundamental_graph",
    "pipeline": "./agent/graph/graph.py:graph"
  },
  "env": ".env"
}
```

For the first pipeline run, temporarily make `coordinate()` in `agent/graph/coordinator.py` return a plan whose only agent is `fundamental`, then restart `langgraph dev`. Leave the real three-agent placeholder for later. A temporary plan looks like this:

```python
def coordinate(state: PipelineState) -> dict:
    return {
        "plan": [
            {
                "agent": "fundamental",
                "question": state["question"],
                "tickers": list(state.get("tickers") or []),
            }
        ],
        "reply": None,
        "feedback": [],
    }
```

In Studio, pick the `pipeline` graph and submit the same question as the initial state, plus `revisions`:

```json
{
  "question": "What was Coca-Cola's revenue last year?",
  "tickers": ["KO"],
  "as_of": "2026-11-01",
  "revisions": 0
}
```

The graph should light up `coordinator` → `fundamental` → `validator`.

The agent nodes on this graph do not read that initial state directly. The coordinator's router uses LangGraph `Send` and passes each agent `{"task": task, "as_of": as_of}`. `task` is one entry from `plan`: `agent`, `question`, and `tickers`. The node calls that agent's existing `handle()` and returns `{"results": {name: Result}}`. If `handle()` raises, the node still returns a `Result` with an `agent_error` gap, so the other agents finish.

If this run fails while saving state, the cause is the `Result` dataclass inside `results`. The Fundamental-only graph avoids that by returning dicts. The full pipeline still stores `Result` objects, which the in-process tests accept and the local server may reject.

### 8. Design the coordinator against that picture

Replace the temporary `coordinate()` with real routing. Check these four questions in Studio and see which nodes run:

| Question | What should run |
| --- | --- |
| "What was KO's revenue?" | fundamental only |
| "What is KO's return this year?" | quant only |
| "If rates rise, what happens to a KO position?" | fundamental, quant, and macro |
| "Give me a pasta recipe" | a `reply`, and no agent node |

The validator on this branch only joins the texts. It never asks for a revision. Routing is still visible, because the nodes that run are exactly the plan.

Signatures to keep, from `plans/graph.md`:

```python
coordinate(state) -> {"plan": [Task, ...]}              # or {"reply": "..."}
validate(state)   -> {"answer": ..., "answer_rows": [...], "citations": [...]}
                  # or {"feedback": [...], "revisions": n + 1}
```

`Task` is `{agent, question, tickers}`. `agent` is `"fundamental"`, `"macro"`, or `"quant"`. `MAX_REVISIONS` is 2. `GAP_OWNER` in `agent/graph/state.py` says who can fill a gap: `price` and `portfolio_math` go to quant, `macro_series` to macro, `filing` to fundamental. `user_input`, `not_disclosed`, and `agent_error` have no owner.

## What not to change on the first pass

- `agent/fundamental/`, `agent/macro/`, and `agent/quant/`. The graph calls each `handle()` as it is.
- The validator's signature. Sanskriti replaces `agent/graph/validator.py` on the `validator` branch.
- `.env`. It stays gitignored.
