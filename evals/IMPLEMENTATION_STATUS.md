# Evaluation implementation status

Branch `feature/comprehensive-evaluation` (never merged into main). Update this file at the end of every session.
Legend: ✅ done · 🔄 in progress · ⏳ not started · ⛔ blocked

## Infrastructure
- ✅ Telemetry hooks: model calls, tokens, latency, tool calls, per-component tags (`agent/telemetry.py`, `agent/loop.py`)
- ✅ Per-component model override via env (`<COMPONENT>_MODEL / _BASE_URL / _API_KEY_ENV`)
- ✅ Runner: resumable, pilot + cost projection, dry run, meta pinning (commit, dataset, snapshots, prompts)
- 🔄 Infrastructure audit (concurrency, cost completeness, latency, resume, ablation labels)

## Dataset and ground truth
- ✅ `dataset_v2.yaml`: 11 base questions x 3 wordings, schema, trajectories, rubrics
- ✅ Independent oracle (`oracle.py`) + tool cross-check
- 🔄 CPI discrepancy: provenance and grading rule
- ⏳ Full canonical set (Cheryl's 48) converted to v2 schema

## Systems and configurations
- ✅ A standalone LLM · B single tool agent · C1 pipeline · C2 judge off · C5 no revision loop
- ⛔ C3 cross-family validator (needs a second provider's key)
- ⏳ C4 runtime bias mitigation

## Grading and metrics
- ✅ Deterministic graders (numbers, entities, disposition, citations, trajectory)
- ✅ pass@k / pass^k, bootstrap over base questions, cost per success, incremental cost, break-even
- 🔄 Offline rubric judge for qualitative items (B03, B09)
- 🔄 Individual specialist evaluation (standalone + in-pipeline)
- ⏳ Human labeling sheet + agreement / kappa
- ⏳ Validator test set (corrupted outputs), precision/recall

## Bias experiments (separate task)
- ⏳ J0-J5 offline judge bias, synthetic probes, Tables E-G

## Runs
- ⏳ Pilot · ⏳ Preliminary (A, B, C1 x 3) · ⏳ Specialist runs · ⏳ Stage 3 (x5 + ablations)

## Known findings
- Macro `macro_change(yoy)` CPI spans 13 months when Oct 2025 is missing (see `findings/cpi_discrepancy.md`)
