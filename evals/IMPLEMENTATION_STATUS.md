# Evaluation implementation status

Branch `feature/comprehensive-evaluation` (never merged into main). Update at the end of every session.
Legend: ✅ done · ⏳ not started · ⛔ blocked · ▶ needs a paid run (Sanskriti, in Codespaces)

Last updated: 2 Dec 2026, session 4 (review fixes, grading rules v2.1). Tests: run `python -m pytest -q` (all passing at push). Commands: `evals/README.md`.
Before any paid run read `evals/PRE_EXECUTION_AUDIT.md`.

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
- ✅ A · B · C1 · C2 (judge off) · C5 (no revisions) · C6 (validator bypassed) · S (specialist)
- ⛔ C3 cross-family validator (wired; needs a second key)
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
- CPI: Oct 2025 missing (data limitation); `macro_change(yoy)` reports a 13-month change as YoY (labelling issue)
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
