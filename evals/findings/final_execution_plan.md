# Final evaluation execution plan

Prepared December 9, 2026 on branch `eval/final-execution-plan`, starting from `main` at `2eb6d70`, which already holds
the fairness fixes (PR #31) and grading v3.2 (PR #32). This branch only adds planning code and the execution script;
no paid calls were made. Script: `evals/final_plan.sh`. Fixed question lists: `evals/final/`. Inputs read: the
Dec 9 fairness audit, `grading_methodology.md`, `IMPLEMENTATION_STATUS.md` and `config_matrix.md`.

## 0. Summary

> **The plan to run is section 8: 150 questions, $25 per API key, about 1.5 hours.** It follows the Dec 9 decision:
> the instructor's key has a fixed rate limit and $25 of credit (a second $25 coupon is possible), and 150 diverse
> questions are run and presented instead of the 1,104. Sections 1-7 are kept for the reasoning behind it.
>
> (Superseded) **Short on time? Use the fast plan (section 7).** It takes about 1.5-2 hours of wall time and about 10 minutes of
> your attention. It runs every configuration at once in separate processes, on the 240-question set with 3 trials,
> and drops the 1,104-question breadth layer. Sections 1-6 describe the full plan it is cut down from.

- **Nothing paid can be reused.** The only saved answers in the repo are 33 Round 1 A2 runs on dataset_v2, made at
  an older commit with older prompts. Round 2's 1,104-question folders were never pushed. Every system has changed
  since those runs: PR #29 changed the model API and reasoning setting, the fairness fixes changed the baseline
  prompts and B's number filter, and the UNRATE ground truth was corrected. So every result is regenerated, at a
  single commit.
- **The design has two layers. Within each layer, every configuration runs the same questions with the same number of
  trials, the same frozen data, the same model and effort, and grading v3.2.**
  - Layer 1 (breadth): all 1,104 bank questions × A, B, C5, C1 × 1 trial. This is the primary comparison, with
    enough questions for narrow intervals.
  - Layer 2 (reliability and ablations): 240 fixed questions × A, A2, B, C1, C2, C2R1, C5, C6 × 3 trials, plus S on
    the 95 questions that belong to one specialist. It contains all 49 dependent multi-domain questions and 49
    independent ones, so that comparison has equal n.
- **Cost (structural estimate, before the pilot measures it):** about 250M tokens and at most about $65 at the
  verified price, likely $35-50 with automatic prompt caching. Wall time is about 10 hours at concurrency 6, split into
  resumable chunks.
- **Three things to settle before paid runs:**
  1. The reasoning-effort setting (my recommendation: `none` for everything, with `medium` as an optional sensitivity
     check).
  2. The A2 data builder. It covers only 85 of the 181 layer-2 answer questions, so the script skips A2 until
     `evals/context.py` is extended. That is free code work, about 2-3 hours.
  3. Freezing the commit before the pilot.

## 1. What exists and what must be rerun

### 1.1 Inventory

| Artifact | Where | Commit / settings | Status |
|---|---|---|---|
| Round 1 A2 runs (33) | `evals/results/a2/` | `a24b367` (dirty tree), dataset_v2, reasoning none, Chat Completions, old prompt hashes (coordinator `650bc70a`, playbook `3c347dea`, quant `20c8a81a`, compiler `5cdacf5e`, standalone_data `0dd705e9`) | **Regrade only, as a historical record.** Prompts, API and A2's own prompt have changed since; never mix with final results |
| Round 2 bank runs (A, B, C1, C5, S, name-fix run; about 6,248 runs) | Not in the repo (Mo's machine) | Pre-fix commit, reasoning none | **Unavailable.** If ever pushed: regrade under v3.2 as history only. The final plan does not depend on them |
| Round 2 headline numbers (A 20.6, B 74.3, C1 73.1, C5 76.0, S 76.5; 89.0 after the in-sample name fix) | Slides and PR text only | As above | **Superseded.** Cite only as "Round 2, pre-registered, single trial, older code" |
| Oracle agreement check | `evals/results/bank_oracle_check.json` | Regenerated Dec 8 with the corrected oracle (555 agree, 0 disagree, 9 without a tool value) | **Reuse.** Phase 0 re-runs `oracle --check` (free) |
| Validator, deterministic mode (36 labelled cases) | `evals/results/validator/deterministic.json` | Re-run free today on `main`: identical result (precision 100%, recall 55.6%) | **Reuse.** Phase 0 refreshes it again at the frozen commit |
| Validator, ai and combined modes | — | Never run | **Missing.** Phase 5, paid, small |
| Specialist (S) results | — | Round 2 only | **Regenerate.** Layer 2 |
| Rate-sensitivity tool validation (Cheryl) | `evals/results/rate_sensitivity_validation_2026-11-10.json` | Made before PR #29 edited `rate_sensitivity.py` | **Re-check (free) only if cited.** It is not part of the architecture comparison |
| Judge-bias experiments, human calibration labels | — | Never run | **Missing.** Bias probes are optional (phase 7). Labels are human work, after phase 3 |
| C3 (validator on another model family) and J1 (judge on another family) | — | Need a second provider's API key, which the team does not have | **Excluded** (not verifiable) |

### 1.2 Classification

- **Reusable as is:** the oracle check, the deterministic validator result, the dataset (`dataset_v3_bank.yaml`, hash
  `9d256cfb346b`), the frozen data snapshots (fundamentals `6adf4b3c63e8`, macro `a8d14c3826ec`, quant
  `fd564b310f8e`), and the grading code (v3.2, Score 2 q1.0, Score 3).
- **Saved answers that only need regrading:** Round 1 A2. Phase 0 regrades a copy into `results/round1-a2-v32/`
  (git-ignored).
- **Invalidated, must be regenerated:**
  - every A, B, C1, C5 and S result;
  - every pipeline result, because of the planned P/E flow, the compiler and validator prompt edits, and the
    Responses API;
  - every baseline result, because of the fairness fixes.
- **Missing, new runs required:**
  - configurations: C2, C2R1 and C6 on the bank, and A2 on the bank;
  - metrics: pass^3 for every configuration, Score 2, and Score 3 (it needs `evidence_numbers`, which only new runs
    record);
  - experiments: the validator ai and combined modes.

## 2. Final experimental design

### 2.1 Fixed for every configuration in a layer

| Setting | Value | How it is enforced |
|---|---|---|
| Questions | Layer 1: all 1,104. Layer 2: `evals/final/layer2_items.txt` (240) | Lists are committed; `python -m evals.final_items --check` |
| Trials | Layer 1: 1. Layer 2: 3 | One runner command per layer |
| Data cutoff | Frozen snapshots above. Each question's own `as_of` (978 at 2026-11-10; the as-of category uses earlier dates) is identical across configs | `meta.json` snapshot hashes; `same_setup` check in the script |
| Model | `gpt-5.6-luna` for every component (OpenAI lists no other snapshot) | `meta.json` `components` |
| Reasoning effort | One value for every component (recommendation: `none`) | `--reasoning-effort`. A differing per-component setting is refused, and a folder refuses a second effort |
| Prompts and rules | Same `ANSWER_RULES` and `DOMAIN_RULES` for A, A2 and B; same resolver lines | Prompt hashes in `meta.json` |
| Grading | Score 1 v3.2, Score 2 q1.0 (provisional), Score 3 | `grading_version` in each graded row |
| Concurrency | Same for every config (default 6), so latency is comparable | `CONC` in the script |
| Code | One committed and pushed commit for phases 1-6 | `clean_tree` refuses uncommitted code; `run.py` refuses to mix commits in one folder; `same_setup` compares folders |

### 2.2 Layer 1: breadth (primary comparison)

All 1,104 questions × A (standalone LLM), B (single tool agent with the number filter), C5 (pipeline without revision
rounds, the pre-registered best) and C1 (pipeline as built and demoed) × 1 trial = 4,416 runs.

This answers whether orchestration beats one agent once both get the same rules and the same untraced-number filter.
It is reported by complexity, category, disposition and source, with Wilson intervals and paired McNemar tests on the
same questions (`bank_report.py`).

### 2.3 Layer 2: reliability, ablations and complexity

240 questions × 3 trials × A, A2, B, C1, C2, C2R1, C5, C6 = 5,760 runs, plus S on the 95 questions owned by one
specialist × 3 = 285 runs (separate folder, because the runner restricts S to owned questions).

| Complexity | In layer 2 | In the bank | Why |
|---|---|---|---|
| multi_domain_dependent (EPS → P/E) | 49 | 49 (all) | The key test for the planned P/E flow and the revision loop |
| multi_domain_independent | 49 | 176 | Matched n for the dependent vs independent comparison |
| multi_domain_synthesis | 30 | 49 | |
| single_domain_calc | 40 | 351 | |
| simple_fact | 35 | 253 | |
| ambiguous_or_unsupported (gap, refuse, clarify, inform) | 34 | 223 | |
| qualitative | 3 | 3 (all) | |

Within each class, questions are spread across categories in proportion to their size (seed 11). All 8
code+judge questions are included.

Layer 2 gives:
- pass@1, pass@3 and pass^3 for every configuration;
- the ablation ladder: C1 vs C2 isolates the AI judge; C2 → C2R1 → C5 → C6 is the revision cap from 2 to 0, then no
  validator;
- B vs C on dependent vs independent questions;
- S vs B and S vs C5 on owned questions (with the caveat that S receives resolved tickers);
- trajectory analysis (`report.py`: tools called, revision rounds, model calls per component);
- validator recovery (what revision rounds fixed).

Layer 1 and layer 2 numbers are never pooled: they are different samples. Overlapping questions are reported once per
layer.

### 2.4 Known limits of this design

1. **A2 is not ready for the bank.**
   - `evals/context.py` builds the data block only for the dataset_v2 oracle types.
   - On bank answer questions it returns "No data files are attached" for 671 of 837 (80%), and 96 of the 181 in
     layer 2. Missing types: `annual_line`, `stat`, `ratio`, `portfolio_tail`, `scenario_return`, `revenue_growth`,
     `pair_correlation` and a few others.
   - As is, A2 would just be A. Phase 3 therefore skips A2 automatically until coverage is complete.
   - Recommendation: extend `context.py` (free, about 2-3 hours, mostly reusing the oracle's own data loaders) before
     the pilot, or drop A2 from the final report.
2. **The 8 code+judge bank questions have no written rubric.**
   - The J5 claim judge has nothing to check them against: it now skips them with a message instead of crashing.
   - `bank_report.py` already excludes them from Score 1.
   - They are covered by Score 2 only.
3. **The judge-bias position and consistency experiments** need rubric questions with saved answers, which the bank
   lacks. Only the synthetic probes (known truth) run, as an option in phase 7.
4. **No held-out name test.** The Dec 9 audit's held-out set of new company wordings is not in this plan, because it
   means new questions. The name fix's effect is therefore still in-sample. Present it that way, or author about 40
   held-out questions as a follow-up.
5. **One model family:** C3 and J1 stay excluded, and self-preference cannot be measured.

## 3. Execution

### 3.1 Phases (each one resumable; each paid phase asks you to type RUN)

| # | Phase | Paid? | What it runs | Produces |
|---|---|---|---|---|
| 0 | Free verification | No | Clean-tree check; 561 tests; `oracle --check`; item-list check; A2 coverage check; validator deterministic; a dry run of the whole chain (run → Score 2 → grade → both reports) on the pilot list; historical regrade of Round 1 A2 | Go/no-go |
| 1 | Pilot | Yes, small | 21 questions (3 per complexity class) × the 8 configs × 1 trial, plus S on its 7; Score 2 on the pilot; projection for phases 2-3 from measured tokens and latency (`final_items --project`) | Real tokens, latency and error rates per class. **Stop and review** |
| 2 | Layer 1 | Yes | 4,416 runs | Score 1 + Score 3 tables; intermediate report |
| 3 | Layer 2 | Yes | 5,760 + 285 runs | pass^3, ablations, complexity, trajectories; intermediate report; `same_setup` check across folders |
| 4 | Score 2 | Yes | Quality judge on every answer and inform response (about 8,700 calls, cached per answer) | Score 2 tables, marked provisional |
| 5 | Validator | Yes, small | ai and combined modes on 36 labelled cases × 3 repeats; recovery analysis (free) | Validator precision/recall by mode |
| 6 | Final reports | No | Regrade all; reports; specialists table; validator report; experiment cards; calibration export (30 answers); manifest | `evals/results/final_MANIFEST.md` |
| 7 | Optional | Yes | 240 questions × B, C5, C1 at `medium` effort (sensitivity); judge-bias probes | Effect of the demo setting |

The pilot is needed because changes since Round 2 are material: the Responses API, new prompts, the fairness
prompts, the B filter and the planned P/E flow. Phase 1 confirms nothing errors or times out on any complexity class
before the expensive phases.

### 3.2 Codespaces commands

```bash
# once: pull the branch, install, put OPENAI_API_KEY in .env
git fetch origin && git checkout eval/final-execution-plan && git pull
pip install -r requirements.txt

# Codespaces stops an idle codespace (30 minutes by default; up to 4 hours in your GitHub Codespaces settings).
# Run inside tmux so a closed browser tab does not kill the run, and re-run the same phase to resume.
tmux new -s eval

bash evals/final_plan.sh 0                                   # free, ~3 min
EFFORT=none CONC=6 bash evals/final_plan.sh 1                # pilot, ~10 min; read the projection it prints
L1_TOKENS=<1.5x phase-2 projection> bash evals/final_plan.sh 2
L2_TOKENS=<1.5x phase-3 projection> bash evals/final_plan.sh 3
bash evals/final_plan.sh 4
bash evals/final_plan.sh 5
bash evals/final_plan.sh 6                                   # free
# optional: bash evals/final_plan.sh 7

# monitoring, from a second tmux window (Ctrl+B then C):
watch -n 30 python -m evals.status evals/results/final-l1    # done/failed per config, tokens, latency so far
tail -f evals/results/final_plan.log
python -c "from evals.budget import ledger_totals; print(ledger_totals())"   # cumulative spend
```

To work in chunks, add `--stop-after 7200` to a phase's run line (no new run starts after 2 hours), then re-run the
same phase. `DRY=1 bash evals/final_plan.sh N` runs any phase with scripted answers. All 8 phases were dry-run end to
end on this branch.

### 3.3 What is recorded

Every result folder's `meta.json` records:
- the commit SHA and whether the tree had uncommitted code (result folders no longer count as uncommitted);
- the dataset path and hash, the oracle hash and the data snapshot hashes;
- every prompt hash;
- the model and endpoint per component, and the reasoning effort;
- the configs, trials and retries.

Every run records per-call telemetry: tokens (input, cached, output, reasoning), latency, the component, tool calls
and failed attempts. Phase 6 writes `final_MANIFEST.md` from these, and checks that layers 1 and 2 share the same
setup.

## 4. Estimates

### 4.1 Price (verified)

OpenAI's model page for `gpt-5.6-luna` lists, per 1M tokens: input $0.20, cached input $0.02, output $1.20. Prompts
over 272K tokens cost more, which never happens here. This matches `evals/prices.yaml`, so the runner's cost columns
are valid.

Two things the page does not state:
- How reasoning tokens are billed. I assume they are billed as output, as for OpenAI's other reasoning models; this
  only matters at `medium` effort.
- Rate limits are not a constraint. The lowest tier allows 2M tokens per minute, and concurrency 6 uses about 0.4M.

### 4.2 Per-run assumptions (reasoning `none`; structural, roughly ±2×)

The only measured telemetry in the repo is Round 1 A2: 4.8K input and 0.16K output tokens, 1 call, 3.0 s per run. The
rest is built from prompt sizes measured in the repo and each system's call structure:
- B's system prompt is about 4.3K tokens, and its 17 tool schemas about 1.8K;
- the coordinator prompt is about 2.8K tokens;
- the specialist prompts are 0.6-1.2K tokens each.

| Config | Model calls | Input tok | Output tok | Seconds | Upper cost/run |
|---|---|---|---|---|---|
| A | 1 | 1.6K | 0.25K | 3 | $0.0006 |
| A2 | 1 | 3K | 0.3K | 4 | $0.0010 |
| B | ~4 | 30K | 0.8K | 15 | $0.0070 |
| S | ~3 | 10K | 0.5K | 8 | $0.0026 |
| C5, C6 | ~6 | 22K | 1.2K | 20 | $0.0058 |
| C2, C2R1 | ~7 | 26K | 1.4K | 25 | $0.0069 |
| C1 | ~8 | 32K | 1.6K | 30 | $0.0083 |

"Upper" means no prompt caching. Repeated system prompts over 1,024 tokens are cached automatically at a 90% discount,
so real input cost should be lower for B and the pipeline.

**A discrepancy to resolve.** The Round 2 report gives $3.10 for 6,248 runs, about $0.0005 per run. That is roughly
ten times below this table, and the files behind it are not in the repo. The pilot settles it: its projection replaces
this table.

### 4.3 Totals by phase (core = phases 1-5)

| Phase | Runs or calls | Tokens | Upper cost | Wall time at concurrency 6 |
|---|---|---|---|---|
| 1 Pilot | 175 runs | ~3.7M | ~$0.90 | ~10 min |
| 2 Layer 1 | 4,416 runs | ~99M | ~$24 | ~3.5 h |
| 3 Layer 2 (+S) | 6,045 runs | ~126M | ~$31 | ~4.8 h |
| 4 Score 2 judge | ~8,700 calls | ~25M | ~$8.50 | ~1.6 h |
| 5 Validator | ~216 calls | ~0.9M | ~$0.20 | ~5 min |
| **Core total** | | **~254M** | **≤ ~$65 (likely $35-50 with caching)** | **~10 h** |
| 7 Optional: `medium` sensitivity | 720 runs | ~32M | ~$10 | ~1.4 h |

These are estimates until phase 1 measures real values. The script's default caps are deliberately loose
(cumulative ceiling 400M tokens). After the pilot, set `L1_TOKENS` and `L2_TOKENS` to 1.5× the projection; the runner
then stops starting new runs at the cap, and nothing in flight is lost.

### 4.4 Metrics reported

- **Score 1:** success, strict success, pass@1, pass@3, pass^3, Wilson 95% intervals, paired differences with
  McNemar tests. Reported by complexity (dependent vs independent), category, disposition, source and owning agent,
  and with filtered vs raw answers for B.
- **Score 3:** unsupported numbers per claim, and the share of answers with at least one unsupported number. For A,
  the figures are reported as unverifiable, with a separate count of those contradicting the reference.
- **Score 2:** the composite and each category, overall and among Score 1 passes, marked provisional.
- **Cost and latency per config:** tokens per run and per success, model calls per run, cost total and per success,
  mean and p95 latency, and tokens by component.
- **Reliability:** pass^k, errors and timeouts, failure reasons, and validator recovery.

## 5. Decisions before paid runs

1. **Reasoning effort.** I recommend `none` for every system, with `medium` only as the optional phase-7 sensitivity
   check.
   - For `none`: it is the setting every earlier result used, it is the cheapest and fastest (both layers finish
     overnight), and the comparison stays fair because every system shares it.
   - Against: the demo runs at `medium` (compiler `low`). The report should say the evaluated setting differs, and
     phase 7 measures how much that matters.
2. **A2.** Extend `context.py` before the pilot, or drop A2 from the final report.
3. **Freeze the commit.** Merge or push every code change, including any A2 fix, before phase 1. Any later code
   change means new result folders, by design.
4. **Human calibration.** After phase 3, two annotators label the 30 exported answers. That is about 2-3 hours each,
   with a pass/fail label plus the five quality scores. Without it, Score 2 stays provisional.

## 6. Code changes on this branch (all free; 561 tests pass)

- `evals/final_items.py` and `evals/final/*.txt`: the fixed pilot and layer-2 lists, a check that the lists still
  match the dataset, and the phase projection from pilot telemetry.
- `evals/final_plan.sh`: the phased script.
- `evals/run.py`: `git_dirty` now ignores `evals/results/`. Otherwise every run after the first would be recorded as
  made on uncommitted code.
- `evals/validator_eval.py` and `evals/bias.py`: they now take `--reasoning-effort` and apply the single-effort rule,
  as `evals.run` and the judges already did.
- `evals/judge.py`: skips code+judge questions that have no written rubric (the bank's 8) instead of crashing.
- `evals/dataset.py` (`for_run`), `evals/specialists.py` and `evals/bias.py`: they now load the dataset the run
  folder was generated from, not dataset_v2. They previously crashed on any bank folder.

## 7. Fast plan (under 2 hours)

### 7.1 What changes, and why it is still a fair comparison

| | Full plan | Fast plan |
|---|---|---|
| Questions | Layer 1: 1,104 × 1 trial; layer 2: 240 × 3 | **240 × 3 only** (`final/layer2_items.txt`), with all 49 dependent and 49 independent questions |
| Configs | Layer 1: A, B, C5, C1. Layer 2: A, A2, B, C1, C2, C2R1, C5, C6, S | A, B, C1, C2, C2R1, C5, C6, S (A2 only once `context.py` is fixed) |
| How they run | One process; configs one after another | **One process per config, all at the same time**, each in its own folder; merged afterwards for reports |
| Score 2 | One folder at a time | One process per config, at the same time |
| Validator ai/combined, effort sensitivity, bias probes | Included or optional | Dropped (they can be added later; the deterministic validator result stays) |

Every config still gets the same 240 questions, 3 trials, data, model, effort, commit and grading.
- The merge step (`final_items --merge`) refuses folders whose commit, dataset, oracle, data, prompts, model or effort
  differ.
- Each process uses the same concurrency, so latency stays comparable.

What is lost:
- The breadth layer. Headline intervals are wider: 720 answers per config instead of 1,104 questions, roughly ±4-5
  points instead of ±2.5.
- The paid validator experiments.

The breadth layer can still be run later, in parallel, in about 1.5 hours, if time allows before the report.

### 7.2 Steps and times

| Step | Command | Paid | Your attention | Wall time |
|---|---|---|---|---|
| Free checks | `bash evals/final_plan.sh 0` | No | Start it | ~2 min |
| Pilot | `bash evals/final_plan.sh f1` | ~$1 | Read the error count and projection | ~5 min |
| Main run | `bash evals/final_plan.sh f2` | ≤ ~$30 | None (leave it in tmux) | **~60 min if your API tier allows 3M tokens/min; ~90 min at the lowest tier with CONC=4** |
| Score 2 + all reports | `bash evals/final_plan.sh f3` | ≤ ~$5 | None | ~10-15 min |
| **Total** | | **≤ ~$36 (upper; caching lowers it)** | **~10 min** | **~1.5-2 h** |

Progress at any time, from a second tmux window: `bash evals/final_plan.sh status`.

### 7.3 The one setting that decides 60 versus 90 minutes

All configs share the account's tokens-per-minute limit. At `CONC=6` per process, the peak is about 3M tokens per
minute: B and the five pipeline configs are each about 0.4-0.7M.

OpenAI's lowest tier for this model allows 2M per minute, and higher tiers allow 10M or more. Check your
organization's limit at platform.openai.com → Settings → Limits.
- **2M per minute:** run with `CONC=4`. f2 takes about 90 minutes.
- **10M per minute or more:** `CONC=6` or `CONC=8` takes about 45-60 minutes.

A rate-limited call is retried. A run that still fails is saved as an error and re-run when you repeat the same
command. The pilot's error count shows whether `CONC` is too high.

### 7.4 Estimates (reasoning `none`, structural; the pilot replaces them)

| Config | Runs | Tokens | Upper cost | Wall at CONC=6 |
|---|---|---|---|---|
| A | 720 | ~1.3M | ~$0.45 | ~6 min |
| B | 720 | ~22M | ~$5.00 | ~30 min |
| C5, C6 | 720 each | ~17M each | ~$4.20 each | ~40 min |
| C2, C2R1 | 720 each | ~20M each | ~$5.00 each | ~50 min |
| C1 | 720 | ~24M | ~$6.00 | ~60 min (sets the wall time) |
| S | 285 | ~3M | ~$0.75 | ~6 min |
| **f2 total** | **5,325** | **~124M** | **≤ ~$30** | **~60 min** (slowest config) |
| f3 Score 2 | ~4,500 calls | ~14M | ≤ ~$5 | ~10 min |

### 7.5 Commands

```bash
tmux new -s eval
git fetch origin && git checkout eval/final-execution-plan && git pull
bash evals/final_plan.sh 0
CONC=4 bash evals/final_plan.sh f1     # use CONC=6 if your limit is 10M tokens/min or more
CONC=4 bash evals/final_plan.sh f2     # leave it running; Ctrl+B then D detaches, `tmux attach -t eval` returns
CONC=4 bash evals/final_plan.sh f3
# results: evals/results/final-fast/all/bank_report/report.md and evals/results/final-fast/all/report.md
```

Codespaces stops an idle codespace after 30 minutes by default. Set the idle timeout to 2-4 hours in your GitHub
Codespaces settings before f2. If it stops anyway, restart it and re-run f2: finished runs are skipped. All four
steps were dry-run end to end on this branch.

## 8. The plan to run: 150 questions, $25 per key, about 1.5 hours

### 8.1 Constraints

- The API key comes from the instructor, so its rate limit is fixed. Assume the lowest published limit for this model,
  2M tokens per minute, which may also be shared with other students.
- $25 of credit per key, with a second $25 coupon possible.
- 150 questions, which are run and presented in place of the 1,104.

### 8.2 The 150 questions (`evals/final/eval150_items.txt`; full table in `evals/final/eval150_selection.md`)

Selection, deterministic with seed 11:
- **Fixed quotas per complexity class.** Dependent and independent multi-domain questions are matched at 30 each,
  for the key comparison.
- **Within each class,** questions are spread across categories and expected behaviours in proportion to their size,
  with at least one per category.
- **Excluded:** the 8 code+judge questions, because they have no written rubric, so Score 1 cannot grade them.

| Complexity | 150 | Bank |
|---|---|---|
| multi_domain_dependent (EPS → P/E) | 30 | 49 |
| multi_domain_independent | 30 | 176 |
| single_domain_calc | 28 | 351 |
| simple_fact | 22 | 253 |
| ambiguous_or_unsupported | 22 | 223 |
| multi_domain_synthesis | 18 | 44 |

Coverage:
- **Categories:** all 41 of the bank's categories (single facts, multi-agent, P/E chains, as-of dates, aliases and
  typos, portfolio risk, judgment, every guardrail, and one per canonical tool test).
- **Expected behaviours:** 110 answer, 18 inform, 13 gap, 5 refuse, 4 clarify.
- **Owning agent:** fundamental 32, quant 22, macro 7, and 89 multi-agent or none.
- **Tickers:** 31. **Historical as-of dates:** 15 questions.

The 150 deliberately over-weight multi-domain and hand-written questions compared with the bank, so the results
describe this set and not the bank's mix. Say so on the slide.

### 8.3 Design

All of these run on the same 150 questions:
- A, A2, B, C1, C2, C2R1, C5, C6. A2 was added Dec 9: `context.py` now builds raw inputs for every bank oracle (all 110 answer questions in the 150; 829 of 837 bank-wide), so `a2_ok` passes and the script includes A2 automatically;
- S, on the 61 questions owned by one specialist.

Trials:
- Up to 3 trials, run as **rounds**: every config does trial 1 in parallel (one process each), then trial 2, then
  trial 3.
- Before each round, `evals/final_budget.py` predicts the round's cost from measured cost per run (the pilot first,
  then the previous round, by complexity). It does not start a round that would pass the budget.
- So if money runs out, every config still has the same questions and the same number of complete trials.
- `report` only merges complete trials.

Everything else is unchanged:
- same commit, data, model, reasoning effort and grading (Scores 1-3);
- the merge refuses mismatched setups;
- each process has a hard dollar cap of 1.5× its predicted share.

### 8.4 Cost and time (structural estimate, upper bound with no prompt caching; the pilot measures the real values)

| Config | Runs (150 × 3) | Tokens | Upper cost |
|---|---|---|---|
| A | 450 | ~0.8M | ~$0.28 |
| B | 450 | ~13.9M | ~$3.13 |
| C1 | 450 | ~15.1M | ~$3.74 |
| C2, C2R1 | 450 each | ~12.3M each | ~$3.10 each |
| C5, C6 | 450 each | ~10.4M each | ~$2.63 each |
| S | 183 | ~1.9M | ~$0.48 |
| **Generation** | **3,333** | **~77M** | **~$19.10 (~$6.40 per trial round)** |
| Pilot (18 questions × 1 trial) | 132 | ~3M | ~$0.76 |
| Score 2 (~2,850 answer/inform responses) | 2,850 calls | ~8M | ~$2.80 |
| **Total** | | **~89M** | **≤ ~$23 upper; likely $12-18 with caching** |

Steps and times:

| Step | Key | Dollar cap | Wall time (CONC=3) |
|---|---|---|---|
| `bash evals/final_plan.sh 0` | none | free | ~2 min |
| `bash evals/final_plan.sh main` (pilot + rounds) | key 1 | pilot ≤ $1.50; rounds ≤ $19 | ~5 min + ~25 min per round (C1 is the slowest) → **~80 min** |
| `bash evals/final_plan.sh main2` (only if `main` stopped before round 3) | key 2 | rounds total ≤ $39 | ~25 min |
| `bash evals/final_plan.sh score2` (`KEY=2` if key 1 has under ~$4 left) | key 1 or 2 | ≤ $0.45 per config | ~8 min |
| `bash evals/final_plan.sh report` | none | free | ~3 min |
| **Total** | | **≤ $25 on key 1 alone if caching works as expected; otherwise key 2 covers round 3 and Score 2** | **~1.5 h (~2 h at CONC=2)** |

Peak load at `CONC=3`: 8 processes × 3 calls ≈ 1.5M tokens per minute, under the lowest limit. The pilot stops the
plan if more than 5 of its runs fail (rate limit or timeout). Then re-run with `CONC=2`.

### 8.5 Commands (Codespace, inside tmux)

```bash
tmux new -s eval
git fetch origin && git checkout eval/final-execution-plan && git pull
# .env: OPENAI_API_KEY=<instructor key>; optional OPENAI_API_KEY_2=<coupon key>
bash evals/final_plan.sh 0
CONC=3 bash evals/final_plan.sh main          # prints spend per round; leave it running (Ctrl+B then D to detach)
CONC=3 bash evals/final_plan.sh main2         # only if main said "STOP before trial 3"
CONC=3 bash evals/final_plan.sh score2        # KEY=2 CONC=3 bash ... to use the second key
bash evals/final_plan.sh report
bash evals/final_plan.sh status               # any time, from a second tmux window
```

Results:
- `evals/results/final150/all/bank_report/report.md`: Scores 1-3; success by complexity, category and behaviour;
  paired tests; pass^k; cost and latency per config.
- `evals/results/final150/all/report.md`: trajectories, ablation pairs, complexity tables.
- `evals/results/final150/S/specialists.md`: the specialists.

What it cannot show:
- The 150 are not a random sample of the bank.
- With 3 trials, intervals are about ±5 points per config.
- The paid validator experiments and the reasoning-effort sensitivity check are left out to stay within budget.
