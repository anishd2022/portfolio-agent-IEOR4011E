# Evaluation configuration matrix (after the fairness fixes, Dec 2026)

Branch `eval/fairness-fixes`. Source of truth: `evals/configs.py`. Background: the Dec 9 fairness audit.

Shared by every row: model `gpt-5.6-luna` (`agent.loop.OPENAI_MODEL`), **one reasoning effort for every component**
set per run with `--reasoning-effort` (default `none`, the setting of every earlier result; `medium` is the demo
setting). A per-component effort that differs is refused (`evals/settings.py`). Same question, as_of, `POLICY`.
`meta.json` records the effort and each component's model and endpoint.

| ID | Requested as | System | Tools | Name resolution | Prompt know-how | Validator | Revision cap | Number filter | Model override |
|---|---|---|---|---|---|---|---|---|---|
| A | Standalone LLM | one model call | none (kept on purpose) | resolver lines in the message (text only) | ANSWER_RULES + DOMAIN_RULES | none | – | none: no evidence to check against | none |
| A2 | (data-given LLM) | one model call + raw data | none | resolver lines | ANSWER_RULES + DOMAIN_RULES | none | – | none: it must compute from raw data, so correct figures are not in its evidence | none |
| B | Single tool-enabled agent | one tool loop, all specialist tools | all | resolver lines (same resolver as the coordinator, Mo's name table) | specialists' prompts + playbook + ANSWER_RULES + DOMAIN_RULES | none | – | **yes**: pipeline's untraced-number rule on its tool returns; raw answer kept (`detail.raw_answer`) and graded (`grade_raw`) | none |
| C1 | Multi-agent, two revisions | LangGraph pipeline | per specialist | coordinator resolver | coordinator + specialists + compiler | code checks + AI content judge | 2 | compiler (always) | none |
| C2 | Multi-agent, two revisions, judge off | pipeline | per specialist | coordinator resolver | same | code checks | 2 | compiler | none |
| **C2R1** (new) | Multi-agent, one revision | pipeline | per specialist | coordinator resolver | same | code checks | **1** | compiler | none |
| C5 | Multi-agent, no revisions, validation kept | pipeline | per specialist | coordinator resolver | same | code checks, single pass | 0 | compiler | none |
| C6 | Multi-agent, validation bypassed | pipeline (bypass graph) | per specialist | coordinator resolver | same | bypassed | – | compiler | none |
| C3 | (prepared) cross-family validator | pipeline | per specialist | coordinator resolver | same | code checks + judge on another provider | 2 | compiler | `VALIDATOR_MODEL/_BASE_URL/_API_KEY_ENV` (restored) |
| S | (component) one specialist | one specialist | own | tickers given by the item | own prompt | none | – | none | none |

Judge (grading, not a system): J5 default; J1 uses `JUDGE_ALT_MODEL/_BASE_URL/_API_KEY_ENV` (restored). The judge
command takes the same `--reasoning-effort`.

Revision-cap ladder (judge off throughout): C2 (2) → C2R1 (1) → C5 (0) → C6 (no validator). C1 vs C2 isolates the
AI judge. The pipeline's own raw (pre-compiler) texts stay in `detail.agent_results[*].text`.

Intentional architectural differences kept: A has no tools and no data; routing, sequencing (planned P/E flow),
validation, revision loops and the compiler are pipeline-only, because they are what is being tested.
