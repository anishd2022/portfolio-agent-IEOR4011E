# Evaluation implementation status

Branch `feature/comprehensive-evaluation` (never merged into main). Update at the end of every session.
Legend: ✅ done · ⏳ not started · ⛔ blocked · ▶ needs a paid run (Sanskriti, in Codespaces)

Last updated: 2 Dec 2026, session 2. Tests: 360 passing. Commands: `evals/README.md` → "Run it".

## Infrastructure
- ✅ Telemetry: every model call (tokens incl. cached/reasoning, latency, component) and tool call; filing search is local (no API cost)
- ✅ Per-component model override via env (`<COMPONENT>_MODEL / _BASE_URL / _API_KEY_ENV`; components: coordinator, fundamental, macro, quant, validator, compiler, judge, standalone, single_agent)
- ✅ Runner: resumable, pilot + cost projection, dry run, meta pinning (commit, dataset, snapshots, prompts)
- ✅ Audit (session 2): telemetry isolated per concurrent run (tested); failed-attempt tokens kept (`usage_all_attempts`); runs never dropped on timeout (flagged); resume re-runs failed trials and grading keeps the latest; one-writer lock; C5 cap set per config, not per run (race fixed); pipeline configs set judge/compiler env explicitly
- ✅ Live progress: `python -m evals.status <dir>`
- ✅ LangGraph Studio verified: all 4 graphs load (`langgraph dev --tunnel --allow-blocking`)

## Dataset and ground truth
- ✅ `dataset_v2.yaml`: 11 base x 3 wordings, trajectories, rubrics, `component_expected` for in-pipeline grading
- ✅ `specialists_v1.yaml`: 14 specialist requests (5 F, 4 M, 5 Q), rules borrowed from v2 (no duplication)
- ✅ Independent oracle + tool cross-check (5/6 exact; CPI is the finding below)
- ✅ CPI discrepancy resolved (`findings/cpi_discrepancy.md`): data gap vs labelling issue; disclosure passes
- ⏳ Cheryl's 48 canonical questions converted to the v2 schema (Stage 5)

## Systems and configurations
- ✅ A standalone LLM · B single tool agent · C1 pipeline · C2 judge off · C5 no revision rounds · S specialist
- ⛔ C3 cross-family validator (wired; needs a second provider's key)
- ⏳ C4 runtime bias mitigation

## Grading and metrics
- ✅ Deterministic graders (numbers incl. sign words, entities, disposition, citations, trajectory, grounding)
- ✅ pass@k / pass^k, bootstrap over base questions, cost per success, incremental cost, break-even
- ✅ Offline rubric judge J0 (blinded, reference-guided, cached, code-authoritative, provisional label)
- ✅ Specialist Table D: standalone vs LLM vs in-pipeline, plus failure attribution
- ⏳ Human labeling sheet + agreement / kappa (needed before judged results stop being provisional)
- ⏳ Validator test set (corrupted outputs), precision/recall

## Bias experiments (separate task, not started)
- ⏳ J1-J5 offline judge bias, synthetic probes, Tables E-G · ⏳ judge self-consistency

## Runs
- ▶ Pilot · ▶ Preliminary A/B/C1 x 3 · ▶ Specialists S/A x 5 · ▶ Judge on both · ⏳ Stage 3 (x5 + C2/C5)

## Known findings
- Macro `macro_change(yoy)` CPI spans 13 months when Oct 2025 is missing; 3.72% reachable via an end date
- Coordinator prompt line 35 still lists 10 companies for filing search (embeddings now cover all); Anish's file, not changed

## Blockers
- Second-provider key for C3 / cross-family judge
- Token prices for `evals/prices.yaml` (cost columns read n/a until filled)
- Human labels (about 30 answers; ideally 2 annotators)
