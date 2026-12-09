# Evaluation implementation status

Branch `feature/comprehensive-evaluation` (never merged into main). Update at the end of every session.
Legend: ✅ done · ⏳ not started · ⛔ blocked · ▶ needs a paid run (Sanskriti, in Codespaces)

Last updated: 9 Dec 2026, grading methodology on branch `eval/scoring-methodology` (off `eval/fairness-fixes`);
fairness fixes on branch `eval/fairness-fixes` (see the sections below); before that
2 Dec 2026, session 4 (review fixes, grading rules v2.1). Tests: run `python -m pytest -q` (all passing at push). Commands: `evals/README.md`.
Before any paid run read `evals/PRE_EXECUTION_AUDIT.md`.

## Final execution plan, 9 Dec 2026 (branch `eval/final-execution-plan`, not merged)
Plan: `findings/final_execution_plan.md` · script: `final_plan.sh` (phases 0-7) · lists: `final/`.
- ✅ Inventory: no reusable paid results (Round 2 folders not in repo; Round 1 A2 is history only); all regenerate
- ✅ Two-layer design: 1,104 x A/B/C5/C1 x 1; 240 x A/A2/B/C1/C2/C2R1/C5/C6 x 3 (+S); all 8 phases dry-run
- ⛔ A2 on the bank: `context.py` has data for 166 of 837 answer items; phase 3 skips A2 until extended
- ▶ Superseded by the 150-question budget plan (plan section 8): `final_plan.sh 0 / main / main2 / score2 / report`,
  150 fixed questions (`final/eval150_items.txt`) x A, B, C1, C2, C2R1, C5, C6 + S, trial rounds within $25 per key
  (`final_budget.py`), ~1.5 h, <= ~$23 upper estimate

## Grading methodology, 9 Dec 2026 (branch `eval/scoring-methodology`, not merged)
Definitions, formulas, edge cases and limitations: `findings/grading_methodology.md`.
- ✅ Score 1: grading rules v3.2 (unit declarations, bare decimal ratios, significant-figure floor, "net loss" sign,
  rate changes in points only, tickers, two contradiction-detection bugs fixed); 50 format regression tests
- ✅ Score 2: anchored 1-5 rubric judge `quality_judge.py` (5 weighted categories, blinded, J5 mitigations, strict
  parse); merged into graded rows as `quality`; report table marked PROVISIONAL
- ✅ Score 3: `provenance.py` (retrieved / derived / user-provided / contextual / oracle-only / unsupported /
  unverifiable); runs now record `detail.evidence_numbers`; report table per config
- ✅ Calibration: q_ columns in annotator sheets, `score-quality` (QWK, within-1, leniency); trust bar QWK >= 0.6
- ✅ Free checks: 561 tests pass; dry-run quality judge, grade and report on the 24-item dry-run folder
- ▶ Regrade (free) every result folder under v3.2; real Score 2 run (paid, small); re-run for exact Score 3 evidence
- ⏳ Human labels: 2 annotators x 30 answers (binary label + five q_ scores)

## Fairness fixes, 9 Dec 2026 (branch `eval/fairness-fixes`, not merged)
Audit: Dec 9 fairness audit (shared separately) · matrix: `findings/config_matrix.md` · details: `CHANGELOG.md`.
- ✅ Baselines A/A2/B: coordinator name resolution (Mo's table) as message lines, compiler formatting rules,
  coordinator finance conventions (`DOMAIN_RULES`); A keeps no tools
- ✅ B: pipeline's untraced-number filter; raw answer kept and graded (`grade_raw`); report table filtered vs raw
- ✅ One reasoning effort for all components and systems (`--reasoning-effort`, default none); recorded in meta.json
- ✅ C3 / J1 per-component model override restored in `agent/loop.py`
- ✅ C2R1 (one revision round) added; ladder C2 (2) → C2R1 (1) → C5 (0) → C6 (bypassed)
- ✅ Oracle: UNRATE 1-year change no longer 13 months; GDP quarter adjacency guarded; CPI already correct
- ✅ Free checks: 488 tests pass; dry run of A, A2, B, C1, C2, C2R1, C5, C6 on a 24-item bank sample graded and reported
- ▶ Results to regenerate (paid, team decision): every Round 2 config (A, B, C1, C5, S and the name-fix run) and
  any Round 1/A2 number you want beside them. Prompts for A/A2/B changed, B's answer is filtered, and PR #29 changed
  the model call for every system since those runs. **Regrade only** (free, if the folders exist): Round 2 and Round 1
  folders under the corrected oracle (K-M05) and grading v3.1, for a historical record of those runs.
- ⏳ Commit every reported result folder (runs.jsonl, graded.jsonl, meta.json). Round 2 folders are not in the repo.

## Infrastructure
- ✅ Telemetry (calls, tokens, latency, tool calls, per component); per-component model/provider override via env
- ✅ Runner: resumable, pilot + projection, dry run, meta pinning, one-writer lock, failed-attempt spend kept
- ✅ Shared spend limits (`evals/budget.py`) on run, judge, validator and bias: per command and cumulative
  (`spend_ledger.jsonl`); overshoot, missing usage and unknown prices documented
- ✅ Dry-run isolation: `dry_run` in meta.json; paid and dry results refuse to share a folder; report banner
- ✅ Representative 7-item pilot; projection by complexity class at 3 trials (reduced and full plans); `--one-formulation`
- ✅ Graph-variant hook (`"graph": "evals.variants:<builder>"`) so future architectures need no runner changes
- ✅ Live progress (`evals.status`), LangGraph Studio verified (4 graphs)

## Dataset and ground truth
- ✅ dataset_v2 (11 x 3) with trajectories, rubrics, component expectations · specialists_v1 (14)
- ✅ Oracle cross-check: 17/18 exact vs tools; CPI explained (`findings/cpi_discrepancy.md`)
- ⏳ Cheryl's 48 canonical questions → v2 schema (Stage 5)

## Configurations
- ✅ A · A2 · B · C1 · C2 (judge off) · C2R1 (one revision) · C5 (no revisions) · C6 (validator bypassed) · S (specialist)
- ⛔ C3 cross-family validator (wired, override restored 9 Dec; needs a second key)
- ⏳ Reserved, documented, not built: C4, C7–C12 (`findings/architecture_experiments.md`)

## Grading, judges, calibration
- ✅ Deterministic graders v2.1: unit, sign, company, metric, period, negation, contradiction; factual vs source
  compliance vs strict success; strict CPI rule; tool-argument grading; 30+ adversarial regression tests
- ✅ Offline rubric judge ladder J0/J3/J4/J5 (+ J1 credential-dependent, J2 pairwise); strict reply parsing with
  verified quotes; filing excerpts and oracle periods as reference
- ✅ Validator evaluation: 36 labelled cases; deterministic results real (precision 100%, recall 55.6%); AI/combined ▶
- ✅ Bias experiments implemented: verbosity, authority, citation, position, consistency, self-preference (⛔ key),
  regrade analyses A/B; all ▶
- ✅ Human calibration export + scoring (human-human, human-judge, kappa, FAR/FRR); labels ⏳ (two annotators)

## Reporting
- ✅ Conditional and end-to-end success; actual spend incl. failed and superseded runs; cost/success on actual
  spend; answer latency vs user latency; cost on all items and by complexity; ablation pairs C1–C2, C2–C5, C5–C6, C1–C6
- ✅ Tables A–C, Table D, validator report, bias Tables E–G, calibration report, experiment cards, plots
  (pass@k vs pass^k, success vs tokens/latency/cost, by complexity, tokens by component, tokens per success)

## Audits
- ✅ Architecture audit (`findings/architecture_audit.md`): no graph bugs; 6 inefficiencies noted; experiments proposed
- ✅ Pre-execution audit (`PRE_EXECUTION_AUDIT.md`)

## Runs (all ▶ unless noted; commands in README section "Run it")
- Next, reduced plan: pilot (21 runs) → prelim-p1 (11 items x A/B/C1 x 3 = 99) → specialists-x1 (14 x S/A x 1 = 28)
- Later: full prelim (297) · specialists x 5 · validator ai/combined · stage3 C1/C2/C5/C6 · bias · calibration labels
- ✅ validator deterministic (free, done)

## Known findings
- CPI: Oct 2025 missing (data limitation); `macro_change(yoy)` reports a 13-month change as YoY (labelling issue,
  tool unchanged; the oracle no longer copies it, 9 Dec)
- Coordinator prompt line 35 stale (10 companies for filing search); not changed (Anish's file)
- Fixed overhead of the pipeline on a simple question: coordinator + AI judge + compiler = 3 model calls

## Remaining grader limitations (heuristic, not semantic)
- Context is read from the nearest company/metric/year in the sentence; unusual phrasing can be misread both ways.
  Check `checks.values[].rejected` and `contradictions` on failures before trusting a low score.
- Contradiction detection skips comparisons ("from", "versus", "prior") and qualified figures (segment, quarterly,
  target); a wrong number framed as a comparison is not caught.
- Window/period cues are required for fundamentals and macro levels only; quant windows fail only when a
  different window is stated.
- Qualitative claims (B03, B09 rubric) still rest on the LLM judge until human calibration.

## Blockers
- Token prices in `evals/prices.yaml` · second-provider key (C3, J1, self-preference) · two human annotators
