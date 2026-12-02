# Evaluation framework

Branch: `feature/comprehensive-evaluation`. **Not merged into main.** Main is pulled in before each paid run so the
results describe the current agents. Owner: Sanskriti.

**Question:** does the multi-agent pipeline answer better than (A) a standalone LLM and (B) a single agent with the
same tools, by how much, at what extra token, latency and dollar cost, and for which kinds of questions?

## Run it (in your Codespace, where `.env` has `OPENAI_API_KEY`)

```bash
git fetch origin && git checkout feature/comprehensive-evaluation && git pull
pip install -r requirements.txt

# 0. Offline check, no API calls, no cost (about 10 seconds)
python -m evals.run --dry-run --configs A B C1 --trials 2 --out evals/results/dryrun

# 1. Pilot: 5 questions x A, B, C1 x 1 trial, then a projected cost for the full run
python -m evals.run --pilot

# 2. Preliminary run (CA review): 33 items x A, B, C1 x 3 trials = 297 runs
python -m evals.run --configs A B C1 --trials 3 --out evals/results/prelim
python -m evals.grade evals/results/prelim
python -m evals.report evals/results/prelim        # -> report.md, tables/*.csv, plots/*.png

# 3. Main run (after budget approval): 5 trials, plus the validator ablations
python -m evals.run --configs A B C1 C2 C5 --trials 5 --out evals/results/stage3
```

- **Stopped or out of credits?** Run the same command with the same `--out` folder. Finished runs are skipped, so a
  teammate can continue with their own key.
- **Cost:** fill `evals/prices.yaml` with the model's prices per 1M tokens. Until then, cost columns read "n/a"
  (never $0). Token counts are always recorded.
- **Speed:** `--concurrency 2` is the default; raise it only if the API rate limit allows.
- **Different code = new folder.** A results folder is tied to one commit and one dataset version. The runner refuses
  to mix them.

## What is compared

| Config | System |
|---|---|
| A | Standalone LLM: same model, no tools or data, may say it cannot verify |
| B | One tool-calling agent with all 15 specialist tools + `report_gap`, the specialists' own prompts and the coordinator's playbook |
| C1 | The LangGraph pipeline as built (coordinator, 3 specialists, validator with code checks + AI judge, compiler) |
| C2 | C1 with only the validator's AI content judge off (`VALIDATOR_JUDGE=off`); deterministic checks stay |
| C5 | C1 with no validation loop (judge off, 0 revision rounds). Offline ablation only |
| C3 | C1 with a different-family validator model. **Blocked:** needs a second provider's key (see `configs.py`) |

All configurations get the same questions, as-of date, model, answer rules (direct answer first, under 200 words,
figures with dates and sources) and policy (no forecasts, ask for missing holdings, label opinions).
Unavoidable differences: B gets 24 tool steps (3 x a specialist's 8), and B's combined prompt is new text.

## Dataset (`dataset_v2.yaml`)

11 base questions x 3 wordings = 33 items, covering every complexity level, from a simple fact up to
cross-agent dependency (JPM P/E), three agents at once (KO), synthesis (MSFT vs NVDA), clarify and refuse.
Built from `tests/queries.yaml` and `evals/canonical_questions_v1.yaml` (Cheryl's), and linked back to them by `source_ids`.

- **Ground truth comes from `oracle.py`**, plain pandas on the frozen snapshots. It never calls the agents' tools.
  `python -m evals.oracle --check` compares the two. 5 of 6 match exactly; the sixth is a real issue (below).
- **Grading rules are fixed before any run.** Changing them needs a new dataset version.
- 9 of 11 base questions are graded **only by code** (number within display precision or tolerance, right
  companies, right disposition). B03 (Apple 10-K on China) and B09 (MSFT vs NVDA) also need a rubric judge plus human
  labels. Until then they are reported separately and marked provisional.

## Metrics (course Topic 11)

- **Outcome:** task success; numerical accuracy; wrong-value rate; grounding (are the figures also in that run's tool
  outputs?), reported separately from correctness.
- **Trajectory:** tool calls; efficiency (shortest valid path / actual, 0 if failed); tool-use accuracy; required
  tools and order; redundant calls; routing recall/precision; corrupt success.
- **System:** pass@k and pass^k (course formulas, per question, then averaged); latency mean/median/p95; tokens,
  model calls and cost per query and per *successful* answer; per-component token split for the pipeline.
- **Comparisons:** success gain with a 95% bootstrap interval that resamples *base* questions (wordings aren't
  independent); token, latency and cost multipliers; extra cost per additional success (only when the gain is
  positive); break-even table over assumed values of avoiding a wrong answer; results by complexity.

## Known issues found so far

- **Macro `macro_change(comparison="yoy")`** compares Oct 2026 with **Sep 2025** (13 months) because Oct 2025 CPI is
  missing, and reports 4.08% as year-over-year. The true latest 12-month change is 3.72% (Sep vs Sep). Not fixed here;
  question B05 measures whether any architecture catches it.

## Not done yet (next steps)

LLM judge for B03/B09 · judge bias experiments (verbosity, authority, position, self-consistency, cross-family) ·
validator test set (corrupted agent outputs) · human labels for about 30 answers (agreement, kappa) ·
standalone per-agent runs · expansion to the full canonical question set.

## Files

`dataset_v2.yaml` questions and rules · `oracle.py` independent expected values · `dataset.py` loader ·
`systems.py` A / B / pipeline · `configs.py` experiment settings · `run.py` generate · `grade.py` grade saved runs ·
`graders.py` checks · `metrics.py` pass@k, bootstrap, cost · `report.py` tables and plots · `fake.py` offline stand-ins ·
`prices.yaml` token prices · `agent/telemetry.py` (shared) records model calls, tokens, latency and tool calls.
