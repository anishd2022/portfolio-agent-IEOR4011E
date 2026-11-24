# Split the validator and the compiler

Last updated 23 Nov 2026. From the 23 Nov meeting with Sanskriti. This is Anish's slice: the architecture and the flow, plus a v0 of each system prompt so the new nodes run. Sanskriti refines the validator checks and the validator prompt, then tests with Minseong. That work waits on this slice, because the feedback loop and the checks share one node today.

`plans/validator.md` describes the node as it is now. This file describes the node it becomes. `plans/graph.md` gets its diagram updated when the code lands.

## What is wrong now

`agent/graph/validator.py` is one node that does two jobs.

1. It checks each subagent result. The checks are code: format, empty text, numbers that match a tool result, citation presence, as-of dates, and gaps. A failed check that another round could fix becomes a short `feedback` string. The graph sends that list to the coordinator, at most `MAX_REVISIONS = 2` times.
2. When it stops checking, the same function writes the one answer the user sees. The system prompt for that writing is `_COMPOSE_SYSTEM` at lines 312–329. There is no `prompt.md`.

Pass and fail are about shape and grounding. A result can name the wrong company, skip a company the task asked for, or answer a different figure, and still pass, as long as every number in the text appears in that agent's rows. The writing step then runs on those results, so a wrong or incomplete answer can be smoothed into the final text before anyone asks whether the question was answered.

## The flow to build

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

Validate the raw subagent results first. Compile only after that. The compiler never sends work back to the coordinator.

- A first-round reply from the coordinator (a refusal, or a clarifying question) still skips the agents, the validator, and the compiler, and goes to `record`.
- A reply on a revision round, such as "the weights are still missing", still goes to the validator so the note is recorded. The validator does not open another round. It falls through to the compiler.
## Both entry points

The split has to show up in both places a person runs the full pipeline. There is one graph, so neither place gets its own copy of the loop.

- `ask_financial_agent.py` calls `build_graph()` in `agent/graph/graph.py` and prints `state["answer"]`. After this change that answer is the compiler's text. The script still prints the plan and any `Sent back:` lines. Its module docstring currently says the validator writes the answer. That sentence is updated to say the compiler does. No routing logic is added to the script.
- LangGraph Studio loads the `pipeline` graph from `langgraph.json`, which points at `agent/graph/graph.py:graph`, the same `build_graph()`. Studio then shows `compiler` after `validator`, and the feedback edge stays on `validator` only. `langgraph.json` does not change.
- The Studio graphs named `fundamental`, `macro`, and `quant` stay one agent each. They do not gain the validator or the compiler.

`python -m agent.graph.graph` uses that same `build_graph()` and needs nothing of its own.

## Who owns which part of this change

| Person | Does | Does not |
| --- | --- | --- |
| Anish | Two nodes, the edges, the state comments, the v0 prompts, and tests that the pass path and the fail path go to the right node | Tune what "a good answer" means. Run the lecture-style evals. |
| Sanskriti, then with Minseong | Replace the v0 validator prompt and add sharper checks, including a yes/no question returning a yes/no | Rewire the graph. The feedback strings stay in the shape below so the coordinator prompt keeps working. |

Out of this slice, and not runtime checks: trajectory efficiency, tool-use accuracy, pass@k and pass^k, and a baseline of one model call against the agent. Those are the evaluation ideas from the 23 Nov lecture.

## The validator node

File: `agent/graph/validator.py`. It checks. It does not write `answer`.

It reads the original `question`, the `as_of` date, the `plan`, and each entry in `results`. The code checks run first, unchanged, on each raw result:

| Check | Fails when | Feedback |
| --- | --- | --- |
| `format` | `text`, `rows`, `passages`, `citations`, or `gaps` missing or the wrong type | `recheck <agent>: ...` |
| `empty` | no text and no rows, or rows and no text | `recheck <agent>: ...` |
| `numbers` | a number in the text is not in that agent's rows, passages, citations, the question, or its task | `recheck <agent>: ...` |
| `citations` | rows came back with no citation | `recheck <agent>: ...` |
| `as_of` | a row is dated after the as-of date | `recheck <agent>: ...` |
| `gaps` | a gap whose owner has not already answered in this run | `<kind>: <name> (asked for by <agent>)` |

`user_input`, `not_disclosed`, `agent_error`, a gap the same agent owns, a gap whose owner already answered, and row warnings stay notes. They are not feedback. `plans/validator.md` has the full table.

The content check runs only when the code checks produced no feedback. It is one model call, no tools. The call is skipped when `VALIDATOR_JUDGE=off`, which the graph tests set, the same way they set `VALIDATOR_COMPOSE=stitch` today. A scripted judge in the tests returns a fixed pass or a fixed problem, so CI does not call OpenAI.

The model sees the original question, each agent's task from the plan, and that agent's raw text, rows, passages, and gaps. It returns JSON:

```json
{"pass": true}
```

or

```json
{"pass": false, "problems": [{"agent": "fundamental", "problem": "MSFT was asked for and is missing."}]}
```

A problem becomes `recheck <agent>: <problem>`, one line, and joins the same `feedback` list as the code checks. The model does not rewrite the agent's text and does not write the user-facing answer.

### When the validator sends work back

All of these have to be true:

- `feedback` is not empty.
- `revisions` is less than 2.
- The coordinator did not already set a `reply` on this revision round.

The return value is only this. The combined answer does not exist yet, and it is not included.

```python
{"feedback": ["recheck fundamental: MSFT was asked for and is missing."], "revisions": 1, "validation": {...}}
```

The agent results stay in state. The coordinator's next prompt gets those lines on `Feedback:`, and a `Prior results:` digest of each agent's text, gaps, and a few row fields (`agent/coordinator/route.py`, `_user_message` and `_digest`). It plans again, usually one agent, or it replies and plans nobody. A re-run replaces only that agent's result.

### When it does not send work back

`feedback` is empty, and the graph goes to the compiler.

- Every code check passed and the content judge passed.
- Or a check failed, but two revisions have already been used. The failures are stored in `validation["notes"]` and are not sent to the coordinator.
- Or the coordinator set a reply on the revision round. That reply is a note. No further round.

## The compiler node

New file: `agent/graph/compiler.py`. This is the writing that `_COMPOSE_SYSTEM` and `_compose_answer` do today, moved out of `validator.py`.

It runs only after the validator. It reads the original `question`, each agent's checked text, the citations, and `validation["notes"]`. It writes `answer`, `answer_rows`, `citations`, and the `validation["answer"]` record (`source`, `attempts`, `rejected`, `error`).

Sentences whose numbers no tool returned are still dropped before the model sees them. A draft that introduces a number not in the findings is sent back to the compiler model, up to two times, then the agents' own text is stitched. That retry stays inside the compiler. It does not go to the coordinator.

`VALIDATOR_COMPOSE=stitch` keeps its meaning and is read by the compiler, so the existing graph tests still skip the model call.

The compiler does not judge whether the question was answered. If the validator passed a thin result through after two failed rounds, the compiler writes from that result and can mention a note only when the answer cannot be given without it. The v0 prompt already says that.

## Prompts

Two files, so the wording can change without editing Python. Each call also gets the original question in the user message.

| Node | Prompt file | User message |
| --- | --- | --- |
| Validator content judge | `agent/graph/validator_prompt.md` | Question, as-of date, each task, each raw result |
| Compiler | `agent/graph/compiler_prompt.md` | Question, each checked text, source labels, notes, and any numbers rejected on the previous draft |

The v0 validator prompt below is a baseline. Sanskriti replaces it after testing. The v0 compiler prompt is the current `_COMPOSE_SYSTEM` text, moved as-is, so the final wording does not change in this slice.

### v0 `agent/graph/validator_prompt.md`

```text
You are the validator. You do not answer the finance question. You do not rewrite an agent's text. You do not compute a number.

The code checks have already passed. You decide whether each agent's result answers the task it was given.

Reply with JSON only. No markdown. Use exactly one of these shapes:

{"pass": true}

{"pass": false, "problems": [{"agent": "fundamental", "problem": "one sentence"}]}

agent is "fundamental", "macro", or "quant". One problem per agent. The sentence names what is missing or wrong. Do not include the agent's answer in the sentence.

Fail a result when it does not answer its task, when a company or series named in the task is absent, or when it is too thin to use (it names the company and then stops). Pass a result that covers its own task even if another agent still owes a different part. An open question such as "should I buy" does not fail for lacking a buy or sell. Do not add facts.
```

### v0 `agent/graph/compiler_prompt.md`

```text
You write the final answer to a finance question from checked findings by several analysts. Open with the direct answer to the question in one or two sentences, then give the supporting points grouped by topic, not by analyst. Answer using all the analysts' findings together: when the question relates two things (for example fundamentals and a stock's return), say how the findings on one bear on the other, using figures that are in the findings. Leave out details that do not help answer the question. Use only the findings. Copy every number exactly as written there, including its unit: do not turn '45,684 million' into '$45.7 billion', and do not round, convert or compute. Cite each figure with its short reference from the Sources list, written exactly as given: a filing in parentheses, e.g. '(MSFT 10-K FY26)', and a price or economic series in words, e.g. 'based on the MSFT price series dated 2026-11-16'. When a later figure comes from the same filing, write '(same filing)'. Never write accession numbers, snapshot ids, filing dates or other identifiers, even if the findings contain them. Mention an item from the notes only if the user explicitly asked for it or the answer cannot be given without it (for example, something the user must provide), in one short sentence; otherwise leave the notes out. Do not add facts, forecasts or advice; label any opinion as an opinion. Keep it under 200 words.
```

## State

`agent/graph/state.py` stays the shared agreement. One comment changes: `answer`, `answer_rows`, and `citations` are written by the compiler, not the validator. `feedback` and `revisions` stay written by the validator. `validation` is written by both: the validator appends checks and the verdict for the round, and the compiler adds the `answer` record.

No new field is required for v0. The original question is already `state["question"]`.

## Files

| File | Change |
| --- | --- |
| `agent/graph/graph.py` | Add the `compiler` node. Validator goes to the coordinator when `feedback` is non-empty, and to the compiler otherwise. Compiler goes to `record`. |
| `agent/graph/validator.py` | Keep the code checks. Add the content judge. Remove `_COMPOSE_SYSTEM`, `_compose_answer`, and the answer return. On a pass, or when a round is no longer allowed, return `feedback: []`. |
| `agent/graph/compiler.py` | New. The moved writing code. |
| `agent/graph/validator_prompt.md` | New. The v0 text above. |
| `agent/graph/compiler_prompt.md` | New. The v0 text above. |
| `agent/graph/state.py` | Comments only: who writes `answer`. |
| `tests/graph/test_validator.py` | Code checks stay. Content-judge cases from the Tests section. Composer cases move out. |
| `tests/graph/test_compiler.py` | New. The moved composer cases, plus the question being passed in. |
| `tests/graph/test_graph_skeleton.py` | Pass goes to the compiler. A failure under the cap goes back to the coordinator. The diagram has no compiler-to-coordinator edge. |
| `tests/test_ask_financial_agent.py` | The script prints the compiled answer, and a failed round prints `Sent back:` before it. |
| `tests/graph/conftest.py` | Set `VALIDATOR_JUDGE=off` next to `VALIDATOR_COMPOSE=stitch`. |
| `plans/graph.md` | Replace the diagram and the signature block when the code lands. |
| `ask_financial_agent.py` | Docstring only. It already calls `build_graph()` and prints `state["answer"]`. Do not add a second loop. |
| `langgraph.json` | No edit. Confirm `pipeline` still points at `agent/graph/graph.py:graph`, and that the three single-agent graphs are unchanged. |

`agent/coordinator/prompt.md` already tells the coordinator what a `recheck <agent>:` line means, and which gap kind goes to which agent. Leave it alone unless a test shows the new problem sentences are being ignored.

## Tests

No test calls OpenAI. `tests/graph/conftest.py` sets `VALIDATOR_COMPOSE=stitch` and `VALIDATOR_JUDGE=off`. A test that wants the content judge passes a scripted function into `validate`. A test that wants the compiler model passes a scripted function into `compile`. The stitch path is the default, so a passing result becomes the agent's own text with no model call.

From the repo root, with the venv active, this is the bar:

```bash
python -m pytest tests/graph tests/test_ask_financial_agent.py -q
python -m agent.graph.graph --draw
```

Both commands exit 0. The drawing names `compiler`, has an edge from `validator` to `compiler`, and has the feedback edge from `validator` to `coordinator`. It has no edge from `compiler` to `coordinator`.

### What already exists and must still pass

These files stay green. They are the regression net for routing, the code checks, and both entry points.

| File | What it already locks |
| --- | --- |
| `tests/graph/test_validator.py` | Format, empty text, untraced numbers, citations, as-of leaks, gaps, warnings, and the two-round cap. |
| `tests/graph/test_graph_skeleton.py` | Only the planned agents run, a first-round reply calls no agent, one agent failing does not drop the other. |
| `tests/graph/test_coordinator.py` | Ticker resolution, one task per agent, a price gap on a revision calling Quant and not Fundamental again. |
| `tests/test_ask_financial_agent.py` | The script prints the plan and the one answer, a follow-up keeps the thread, two companies share one call, a price gap comes back through the coordinator. |
| `tests/graph/test_fundamental_graph.py`, `test_macro_graph.py`, `test_quant_graph.py` | The three single-agent Studio graphs. They do not gain a validator or a compiler. |

`test_a_clean_result_becomes_the_answer_with_its_rows_and_citations` and the composer tests in `test_validator.py` (`test_a_composed_answer_is_used_only_when_every_number_is_checked` through `test_the_composer_is_on_unless_stitch_is_set`) currently call `validate` and expect `answer`. After the split, `validate` does not write `answer`. Those assertions move to `tests/graph/test_compiler.py` and call `compile`. The code-check tests stay on `validate` and keep asserting `feedback` and `validation` only.

`test_a_bad_first_answer_is_fixed_on_the_second_round`, `test_the_loop_stops_after_the_last_revision`, and `test_a_coordinator_reply_on_a_revision_round_still_gets_an_answer` stay as graph tests. They already run `build_graph`. After the split the answer they read is the compiler's, and the coordinator is still not called from the compiler.

### Validator, in `tests/graph/test_validator.py`

Code checks keep their current assertions. Add these.

| Test | Setup | Assert |
| --- | --- | --- |
| `test_a_pass_returns_no_feedback_and_no_answer` | A clean quant result. Judge off. | `feedback` is `[]`. The return has no `answer`, `answer_rows`, or `citations`. `validation["verdict"]` is `pass`. |
| `test_a_content_miss_is_a_recheck_line` | Code checks pass. The scripted judge returns a problem for `fundamental`: "MSFT was asked for and is missing." `revisions` is 0. | No `answer`. `revisions` is 1. The only feedback line is `recheck fundamental: MSFT was asked for and is missing.` |
| `test_a_content_miss_on_the_last_round_is_a_note` | The same judge failure, with `revisions` already 2. | `feedback` is `[]`. The problem is in `validation["notes"]`. No `answer` on this return. |
| `test_a_code_failure_does_not_call_the_judge` | An untraced number, and a judge that raises if called. | Feedback is the existing `recheck quant:` numbers line. The judge was not called. |
| `test_the_judge_sees_the_question_and_each_raw_result` | A scripted judge records its arguments. | The question string and each agent's text are in that record. |
| `test_judge_off_skips_the_model` | `VALIDATOR_JUDGE=off` and a clean result. | `feedback` is `[]` and no judge function ran. |
| `test_a_coordinator_reply_on_a_revision_blocks_another_round` | `revisions` is 1, `reply` is set, and the judge would fail. | `feedback` is `[]`. The reply is kept for the compiler as a note. |

### Compiler, in `tests/graph/test_compiler.py`

Move the composer tests here. They call `compile`, not `validate`.

| Test | Setup | Assert |
| --- | --- | --- |
| `test_a_clean_result_is_stitched_into_the_answer` | One quant result whose text matches its row. Stitch. | `answer` is that text. `answer_rows` and `citations` are copied. `validation["answer"]["source"]` is `stitched`. |
| `test_two_agents_are_labelled_in_the_stitch` | Fundamental and quant both passed. | The answer contains both texts, labelled Filings and Market data. |
| `test_a_draft_with_an_unchecked_number_is_sent_back_to_the_compiler_only` | A scripted compiler model writes `99%`, then writes the grounded number. | The second draft is the answer. `validation["answer"]["rejected"]` records `99%`. The return has no `feedback`. |
| `test_after_two_bad_drafts_the_stitch_is_used` | The model writes an untraced number three times. | The answer is the stitched agent text. |
| `test_a_compiler_error_keeps_the_stitch` | The model raises. | The answer is the stitched text, and `validation["answer"]["error"]` names the exception. |
| `test_the_compiler_is_given_the_original_question` | The scripted model records the user message. | That message starts with the question from state. |
| `test_stitch_skips_the_model` | `VALIDATOR_COMPOSE=stitch`. | The model is not called. |

### The graph, in `tests/graph/test_graph_skeleton.py`

These run `build_graph` with a fake coordinator and fake agents, the same way `test_a_bad_first_answer_is_fixed_on_the_second_round` does.

| Test | Setup | Assert |
| --- | --- | --- |
| `test_a_pass_goes_to_the_compiler_and_not_back_to_the_coordinator` | One clean agent. Judge off. | The coordinator ran once. `answer` is the agent's text. `feedback` is `[]` and `revisions` is 0 after `record`. |
| `test_a_content_failure_returns_to_the_coordinator_without_an_answer_yet` | Judge fails the first round and passes the second. | The coordinator ran twice. The second call's feedback starts with `recheck`. The final `answer` is present and the first-round text is not what was compiled if the re-run replaced it. |
| `test_the_compiler_never_calls_the_coordinator` | A compiler model that would need a retry for an untraced number, then a good draft. | The coordinator ran once. The compiler model ran twice. |
| `test_two_failed_rounds_still_reach_the_compiler` | Every round fails the numbers check. | The coordinator ran `1 + MAX_REVISIONS` times. `answer` is present. The unresolved failure is in `validation["notes"]`. |
| `test_a_first_round_reply_skips_the_validator_and_the_compiler` | Coordinator returns a reply and an empty plan. | No agent ran. `answer` is absent. The reply is the text in state. |
| `test_a_revision_reply_still_gets_an_answer` | Round 1 fails, the coordinator then sets a reply and an empty plan. | `answer` is present. The coordinator was not called a third time. |
| `test_the_diagram_names_the_compiler_and_not_a_path_back` | `python -m agent.graph.graph --draw`, also asserted from `mermaid()`. | `compiler` is in the text. `validator` links to `compiler`. `compiler` does not link to `coordinator`. |

### The script, in `tests/test_ask_financial_agent.py`

The script calls the same `build_graph()`, so the graph tests are the routing proof. These two lock the printed output.

| Test | Setup | Assert |
| --- | --- | --- |
| `test_a_pass_prints_the_compiled_answer` | One scripted agent, judge off. | stdout contains the stitched answer and `verdict: pass`. It does not contain `Sent back:`. |
| `test_a_content_failure_prints_sent_back_and_then_the_answer` | Judge fails once, then the re-run passes. | stdout contains `Sent back:` and the `recheck` line, then the final answer. `Agents called` names the agent once. |

### Not in this test pass

Live questions, prompt quality, a yes/no check, and whether the compiled paragraph dropped a company the agents covered. Sanskriti and Minseong add those after this slice. A test here that needs a real model to decide "is this a good answer" is the wrong test.

## Left for Sanskriti

- The real wording of `validator_prompt.md`, after she and Minseong run questions.
- A rule that a yes/no question must come back with a yes or a no.
- Whether the compiler's text should be checked, after it is written, for dropping a company the agents did cover. That check is not in this slice. The compiler does not loop.
