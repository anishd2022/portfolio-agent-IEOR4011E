# Evaluation framework

Branch: `feature/comprehensive-evaluation`. **Not merged into main.** Main is pulled in before each paid run so the
results describe the current agents. Owner: Sanskriti.

**Question:** does the multi-agent pipeline answer better than (A) a standalone LLM and (B) a single agent with the
same tools, by how much, at what extra token, latency and dollar cost, and for which kinds of questions?

## Run it (in your Codespace, where `.env` has `OPENAI_API_KEY`)

```bash
# setup (once per Codespace)
git fetch origin && git checkout feature/comprehensive-evaluation && git pull
pip install -r requirements.txt

# 1. Free verification (no API calls, no cost): tests, oracle, dry runs through the whole chain.
#    Dry-run folders are flagged in meta.json; paid commands refuse them and vice versa.
python -m pytest -q
python -m evals.oracle --check
python -m evals.run --dry-run --configs A B C1 --trials 3 --one-formulation --out evals/results/dryrun-prelim
python -m evals.judge evals/results/dryrun-prelim --dry-run
python -m evals.grade evals/results/dryrun-prelim && python -m evals.report evals/results/dryrun-prelim

# 2. Small representative paid pilot: 7 items (one per complexity class: B01 simple, B06 quant calc,
#    B03 qualitative, B07 dependent, B08 three-agent, B09 synthesis, B10 clarify) x A, B, C1 x 1 trial = 21 runs.
#    Prints the projected tokens/cost for the reduced plan and the full plan at 3 trials, by complexity class.
python -m evals.run --pilot --out evals/results/pilot --max-tokens 1500000 --max-total-tokens 20000000
python -m evals.judge evals/results/pilot --max-tokens 100000      # B03 and B09 answers: 2 items x 3 configs = 6 calls
python -m evals.grade evals/results/pilot && python -m evals.report evals/results/pilot

# 3. Reduced preliminary comparison: one formulation of each of the 11 base questions x A, B, C1 x 3 trials = 99 runs.
#    Set --max-tokens to ~1.5x the pilot's "one formulation" projection (the value below is a ceiling).
python -m evals.run --configs A B C1 --trials 3 --one-formulation --out evals/results/prelim-p1 \
    --max-tokens 6000000 --max-total-tokens 20000000
python -m evals.judge evals/results/prelim-p1 --max-tokens 300000 --max-total-tokens 20000000
python -m evals.grade evals/results/prelim-p1 && python -m evals.report evals/results/prelim-p1

# 4. Exploratory specialists: 14 questions x specialist (S) and standalone LLM (A) x 1 trial = 28 runs
python -m evals.run --dataset evals/specialists_v1.yaml --configs S A --trials 1 --out evals/results/specialists-x1 \
    --max-tokens 1000000 --max-total-tokens 20000000
python -m evals.judge evals/results/specialists-x1 --max-tokens 100000 --max-total-tokens 20000000
python -m evals.grade evals/results/specialists-x1
python -m evals.specialists --standalone evals/results/specialists-x1 --pipeline evals/results/prelim-p1   # Table D

# Later, full datasets (kept unchanged): 33 items x A, B, C1 x 3 = 297 runs; specialists x 5 = 140 runs
python -m evals.run --configs A B C1 --trials 3 --out evals/results/prelim --max-tokens <1.5x projection>
python -m evals.run --dataset evals/specialists_v1.yaml --configs S A --trials 5 --out evals/results/specialists

# 5. Offline grading (free) and the rubric judge for the qualitative items (small cost, cached)
python -m evals.judge evals/results/prelim          # B03, B09 answers only; re-running skips judged answers
python -m evals.grade evals/results/prelim
python -m evals.judge evals/results/specialists && python -m evals.grade evals/results/specialists

# 6. Reports (free: read saved files only)
python -m evals.report evals/results/prelim         # -> report.md, tables/*.csv, plots/*.png
python -m evals.specialists --standalone evals/results/specialists --pipeline evals/results/prelim   # -> Table D
python -m evals.cards                               # experiment cards (hypothesis, method, expected, actual)

# 7. Validator on 36 labelled outputs
python -m evals.validator_eval --mode deterministic          # free (already run: see results/validator)
python -m evals.validator_eval --mode ai --repeats 3         # paid, ~108 small calls
python -m evals.validator_eval --mode combined --repeats 3   # paid, ~108 small calls
python -m evals.validator_eval --recovery evals/results/stage3   # end-to-end recovery from saved pipeline runs

# 8. Validator ablations end to end (after the prelim run)
python -m evals.run --configs C1 C2 C5 C6 --trials 5 --out evals/results/stage3 --max-tokens 20000000

# 9. Judge bias (regrades saved answers; probes are small and paid)
python -m evals.bias probes --judges J0 J3 J4 J5 --repeats 3
for J in J0 J3 J4; do python -m evals.judge evals/results/prelim --judge-id $J; done
python -m evals.bias position --run evals/results/prelim --judges J0
python -m evals.bias consistency --run evals/results/prelim --judge J0 --repeats 5
python -m evals.bias report --run evals/results/prelim        # Tables E, F, G
python -m evals.bias selfpref                                 # only with GEN_ALT_* and JUDGE_ALT_* (2nd provider)

# 10. Human calibration
python -m evals.calibration export evals/results/prelim --n 30   # two blinded sheets + instructions
python -m evals.calibration score evals/results/prelim           # after both annotators fill `label`
python -m evals.calibration score-quality evals/results/prelim   # Score 2 vs humans (after the q_ columns are filled)

# 11. Three scores (definitions: findings/grading_methodology.md). evals.grade writes Score 1 (`grade`),
#     Score 3 (`provenance`, free) and Score 2 (`quality`, if scored); bank_report prints all three.
python -m evals.quality_judge evals/results/<run> --dry-run           # free plumbing check on a dry-run folder
python -m evals.quality_judge evals/results/<run> --max-tokens 400000 # PAID: Score 2 rubric judge, cached
python -m evals.grade evals/results/<run> && python -m evals.bank_report evals/results/<run> --out evals/results/<run>/report

# Spend limits on every paid command (run, judge, validator_eval, bias), shared code in evals/budget.py:
#   --max-tokens N / --max-cost USD                this command only (dollars need prices.yaml)
#   --max-total-tokens N / --max-total-cost USD    this command plus everything in evals/results/spend_ledger.jsonl
# evals.run stops starting new runs (in-flight runs finish: overshoot <= concurrency x one run); judge, validator
# and bias refuse each call past the limit (overshoot <= concurrency calls). Calls without usage are counted
# separately and not in the limit. Any paid command has a free plumbing check: add --dry-run (run, judge, bias)

# Resume an interrupted run: repeat the exact same command (same --out). Finished trials are skipped,
# failed ones are retried. A teammate can resume with their own key.

# Monitor live, from a second terminal
watch -n 20 python -m evals.status evals/results/prelim
tail -f evals/results/prelim/runs.jsonl | cut -c1-200

# LangGraph Studio (graphs: pipeline, fundamental, macro, quant)
pip install "langgraph-cli[inmem]"
langgraph dev --tunnel --allow-blocking   # open the "Studio UI" link it prints; Ctrl+C to stop
```

- **Cost:** fill `evals/prices.yaml` with the model's prices per 1M tokens. Until then, cost columns read "n/a"
  (never $0). Token counts are always recorded, including failed attempts.
- **Speed:** `--concurrency 2` is the default; raise it only if the API rate limit allows. Latency is measured per
  run under that concurrency, so compare configurations run with the same setting.
- **Different code = new folder.** A results folder is tied to one commit and one dataset version. The runner refuses
  to mix them. Pull main into this branch, commit, then use a new `--out`.
- **Studio in Codespaces:** `--tunnel` gives Studio a public HTTPS address for the local server, because the browser
  cannot reach the Codespace's 127.0.0.1. Without it, use `langgraph dev --allow-blocking` and the port-2024
  forwarded address. Studio runs make real model calls.

## What is compared

| Config | System |
|---|---|
| A | Standalone LLM: same model, no tools or data, may say it cannot verify |
| B | One tool-calling agent with all 15 specialist tools + `report_gap`, the specialists' own prompts and the coordinator's playbook; the pipeline's untraced-number filter on its answer (raw answer kept and graded) |
| C1 | The LangGraph pipeline as built (coordinator, 3 specialists, validator with code checks + AI judge, compiler) |
| C2 | C1 with only the validator's AI content judge off (`VALIDATOR_JUDGE=off`); deterministic checks stay |
| C2R1 | C2 with at most one revision round (judge off). Offline ablation only |
| C5 | C1 with no validation loop (judge off, 0 revision rounds). Offline ablation only |
| C3 | C1 with a different-family validator model. **Blocked:** needs a second provider's key (see `configs.py`) |
| C6 | C1 with the validator node bypassed (no checks, no judge, no revisions). Offline ablation only |
| S | One specialist (Fundamental, Macro or Quant) given a well-formed request; with `specialists_v1.yaml` |
| C4, C7–C12 | Reserved for the post-CA architecture experiments (`findings/architecture_experiments.md`) |

All configurations get the same questions, as-of date, model, one reasoning effort for every component
(`--reasoning-effort`, default `none`; see `settings.py`), answer rules (direct answer first, under 200 words,
figures with units, dates and sources in the compiler's citation style), finance conventions (`DOMAIN_RULES`), the
coordinator's name resolution (Resolved/Unresolved/Not covered lines) and policy (no forecasts, ask for missing
holdings, label opinions). Full matrix: `findings/config_matrix.md`. **Commit every result folder you report**
(`runs.jsonl`, `graded.jsonl`, `meta.json`); dry-run folders are ignored by git.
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

## Individual specialists (Table D)

`specialists_v1.yaml`: 14 requests phrased as the coordinator sends them (5 Fundamental, 4 Macro, 5 Quant), reusing
dataset v2's oracle values and rules. Config S calls the agent's `handle()` directly, so coordinator errors are not
blamed on it; config A answers the same questions without tools. In-pipeline performance grades each agent's own
text inside C1 runs against `component_expected`, and splits pipeline failures into "a specialist was wrong" and
"every specialist was right, so the coordinator or compiler lost it".

## Second provider (credential-dependent)

Any component can use another OpenAI-compatible provider: set `<COMPONENT>_MODEL`, `<COMPONENT>_BASE_URL` and
`<COMPONENT>_API_KEY_ENV` (the name of the variable holding that key) in `.env`. Components used here: `VALIDATOR`
(config C3), `JUDGE_ALT` (judge J1), `GEN_ALT` (self-preference generator). Check the provider's documentation for
its OpenAI-compatible endpoint URL before use.

## Offline judge (rubric items)

`judge.py` grades B03, B09 and SF5 against the rubric and reference facts. Judges: J0 naive, J3 +length neutrality,
J4 +evidence/citation checks, **J5 combined (the default for grading)**, J1 = J0's prompt on another model family,
J2 = pairwise both-orders protocol (`bias.py`). It sees no configuration, architecture or
model names, and pipeline labels are stripped. It reports claim-by-claim findings; code decides the verdict. A
failed code check can never be overruled. The judge uses the default model unless `JUDGE_MODEL` / `JUDGE_BASE_URL` /
`JUDGE_API_KEY_ENV` are set, so it is same-family for now. **Every judged number is provisional until human
calibration.**

## Known issues found so far

- **CPI year-over-year (B05):** see `findings/cpi_discrepancy.md`. Oct 2025 is absent from the data (a limitation);
  `macro_change(yoy)` then reports a 13-month change as year-over-year (a labelling issue, not fixed here). Answers
  that disclose the limitation pass.

## Not done yet (next steps)

Judge bias experiments (verbosity, authority, position, self-consistency, cross-family) ·
validator test set (corrupted agent outputs) · human labels for about 30 answers (agreement, kappa) ·
standalone per-agent runs · expansion to the full canonical question set.

## Files

`dataset_v2.yaml` questions and rules · `oracle.py` independent expected values · `dataset.py` loader ·
`systems.py` A / B / pipeline · `configs.py` experiment settings · `run.py` generate · `grade.py` grade saved runs ·
`graders.py` checks · `judge.py` rubric judge · `specialists.py` Table D · `status.py` progress ·
`specialists_v1.yaml` specialist questions · `findings/` investigations · `CHANGELOG.md` rule changes · `metrics.py` pass@k, bootstrap, cost · `report.py` tables and plots · `fake.py` offline stand-ins ·
`prices.yaml` token prices · `agent/telemetry.py` (shared) records model calls, tokens, latency and tool calls.
