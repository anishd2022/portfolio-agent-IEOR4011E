# Evaluation implementation status

Branch `feature/comprehensive-evaluation` (never merged into main). Update at the end of every session.
Legend: ✅ done · ⏳ not started · ⛔ blocked · ▶ needs a paid run (Sanskriti, in Codespaces)

Last updated: 2 Dec 2026, session 3. Tests: run `python -m pytest -q` (all passing at push). Commands: `evals/README.md`.
Before any paid run read `evals/PRE_EXECUTION_AUDIT.md`.

## Infrastructure
- ✅ Telemetry (calls, tokens, latency, tool calls, per component); per-component model/provider override via env
- ✅ Runner: resumable, pilot + projection, dry run, meta pinning, one-writer lock, failed-attempt spend kept
- ✅ Spend limits: `--max-tokens`, `--max-cost` (needs prices)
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
- ✅ Deterministic graders; offline rubric judge ladder J0/J3/J4/J5 (+ J1 credential-dependent, J2 pairwise)
- ✅ Validator evaluation: 36 labelled cases; deterministic results real (precision 100%, recall 55.6%); AI/combined ▶
- ✅ Bias experiments implemented: verbosity, authority, citation, position, consistency, self-preference (⛔ key),
  regrade analyses A/B; all ▶
- ✅ Human calibration export + scoring (human-human, human-judge, kappa, FAR/FRR); labels ⏳ (two annotators)

## Reporting
- ✅ Tables A–C, Table D, validator report, bias Tables E–G, calibration report, experiment cards, plots
  (pass@k vs pass^k, success vs tokens/latency/cost, by complexity, tokens by component, tokens per success)

## Audits
- ✅ Architecture audit (`findings/architecture_audit.md`): no graph bugs; 6 inefficiencies noted; experiments proposed
- ✅ Pre-execution audit (`PRE_EXECUTION_AUDIT.md`)

## Runs (all ▶ unless noted)
- Pilot · prelim A/B/C1 x 3 · specialists S/A x 5 · judge J5 · validator ai/combined · stage3 C1/C2/C5/C6 x 5 ·
  bias probes / position / consistency / regrade · calibration labels · ✅ validator deterministic (free, done)

## Known findings
- CPI: Oct 2025 missing (data limitation); `macro_change(yoy)` reports a 13-month change as YoY (labelling issue)
- Coordinator prompt line 35 stale (10 companies for filing search); not changed (Anish's file)
- Fixed overhead of the pipeline on a simple question: coordinator + AI judge + compiler = 3 model calls

## Blockers
- Token prices in `evals/prices.yaml` · second-provider key (C3, J1, self-preference) · two human annotators
