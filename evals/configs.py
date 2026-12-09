"""Experiment configurations. Each one is a system plus the environment it runs under.

Primary comparison: A, B, C1. Diagnostic ablations: C2, C2R1, C5, C6 (offline only), C3 (prepared).
Configurations change process-wide settings (environment variables, the revision cap), so the
runner executes one configuration at a time.

Configuration matrix (fairness fixes, Dec 2026; evals/findings/config_matrix.md has the full table).
Every config uses the same model (agent.loop.OPENAI_MODEL) and one reasoning effort for every component, set per
run with --reasoning-effort (evals/settings.py; default none). Only C3 overrides one component's model.

| ID   | System                 | Validator                      | Revision cap | Number filter                           |
|------|------------------------|--------------------------------|--------------|-----------------------------------------|
| A    | standalone LLM         | none                           | -            | none (no tools, no evidence)            |
| A2   | LLM + raw data         | none                           | -            | none (computes from raw data)           |
| B    | single tool agent      | none                           | -            | yes, on tool returns; raw kept + graded |
| C1   | pipeline               | code checks + AI judge         | 2            | compiler (always)                       |
| C2   | pipeline               | code checks                    | 2            | compiler (always)                       |
| C2R1 | pipeline               | code checks                    | 1            | compiler (always)                       |
| C5   | pipeline               | code checks, single pass       | 0            | compiler (always)                       |
| C6   | pipeline               | bypassed                       | -            | compiler (always)                       |
| C3   | pipeline               | code checks + cross-family judge | 2          | compiler (always)                       |
| S    | one specialist         | none                           | -            | none (graded per specialist)            |
"""

from __future__ import annotations

CONFIGS: dict[str, dict] = {
    "A": {
        "system": "standalone",
        "label": "Standalone LLM (no tools, no data)",
        "env": {},
    },
    "A2": {
        "system": "standalone_data",
        "label": ("LLM with the question's raw data in its prompt (no tools; perfect retrieval from the oracle spec, "
                  "raw facts/closes/observations only, never the computed answer)"),
        "env": {},
    },
    "B": {
        "system": "single_agent",
        "label": ("Single tool-enabled agent (all specialist tools, one agent); the pipeline's untraced-number filter "
                  "applied to its answer, raw answer kept and graded"),
        "env": {},
        "number_filter": True,
    },
    # Pipeline configs set VALIDATOR_JUDGE and VALIDATOR_COMPOSE explicitly, so a value left in the
    # shell (tests set them to off/stitch) cannot silently change what C1 measures.
    "C1": {
        "system": "pipeline",
        "label": "Multi-agent pipeline as built: validator code checks + AI content judge, up to 2 revision rounds, compiler model",
        "env": {"VALIDATOR_JUDGE": "on", "VALIDATOR_COMPOSE": "model"},
    },
    "C2": {
        "system": "pipeline",
        "label": "C1 with only the validator's AI content judge off; code checks, revision rounds and compiler kept",
        "env": {"VALIDATOR_JUDGE": "off", "VALIDATOR_COMPOSE": "model"},
    },
    "C2R1": {
        "system": "pipeline",
        # Between C2 (cap 2) and C5 (cap 0): with C2 and C5 it gives the revision-cap curve 2 -> 1 -> 0.
        "label": "C2 with at most one revision round (judge off, code checks, compiler kept)",
        "env": {"VALIDATOR_JUDGE": "off", "VALIDATOR_COMPOSE": "model"},
        "max_revisions": 1,
    },
    "C5": {
        "system": "pipeline",
        # Ablation of C2 (not of C1): C2 and C5 differ ONLY in the revision rounds, so C2 vs C5 isolates the
        # revision loop. C1 vs C5 would mix the judge and the loop.
        "label": ("C2 ablation: C2 with no revision rounds (judge off, code checks run once, compiler still drops "
                  "sentences whose numbers no tool returned). C2 vs C5 = value of the revision loop"),
        "env": {"VALIDATOR_JUDGE": "off", "VALIDATOR_COMPOSE": "model"},
        "max_revisions": 0,
    },
    "C6": {
        "system": "pipeline",
        "label": ("C1 with the validator node bypassed (no code checks, no AI judge, no revisions); agents go straight "
                  "to the compiler, which still drops sentences with untraced numbers. Offline ablation only"),
        "env": {"VALIDATOR_JUDGE": "off", "VALIDATOR_COMPOSE": "model"},
        "graph": "evals.variants:build_bypass_validation",
    },
    "S": {
        "system": "specialist",
        "label": "One specialist agent given a well-formed request (use with --dataset evals/specialists_v1.yaml)",
        "env": {},
    },
    "C3": {
        "system": "pipeline",
        "label": "Pipeline with a cross-family runtime validator (needs a second provider's key)",
        # Fill these three in .env (never in this file) and run with --configs C3:
        #   VALIDATOR_MODEL=<model name>  VALIDATOR_BASE_URL=<OpenAI-compatible endpoint>
        #   VALIDATOR_API_KEY_ENV=<name of the env variable holding that provider's key>
        "env": {"VALIDATOR_JUDGE": "on", "VALIDATOR_COMPOSE": "model"},
        "requires_env": ["VALIDATOR_MODEL", "VALIDATOR_BASE_URL", "VALIDATOR_API_KEY_ENV"],
    },
}

PRIMARY = ["A", "B", "C1"]
DATA_BASELINE = ["A2"]  # Round 2: separates the value of having the data from the value of tools and agents
ABLATIONS = ["C2", "C2R1", "C5", "C6"]  # judge off · one revision round · no revision rounds · validator bypassed

# Which component each ablation pair isolates (new vs base: they differ only in that component).
ABLATION_PAIRS = [
    ("C1", "C2", "AI content judge"),
    ("C2", "C5", "revision loop (C5 is an ablation of C2)"),
    ("C2", "C2R1", "second revision round"),
    ("C2R1", "C5", "first revision round"),
    ("C5", "C6", "single-pass validator checks"),
    ("C1", "C6", "whole validator node (checks + judge + revisions)"),
]

# Reserved for the post-CA architecture experiments (findings/architecture_experiments.md). Not runnable yet.
RESERVED = {
    "C4": "runtime validator bias mitigation",
    "C7": "conditional AI validation",
    "C8": "direct return of a verified single-specialist answer (no LLM compiler)",
    "C9": "conditional compilation (LLM compiler only for multi-agent synthesis)",
    "C10": "upfront dependency planning",
    "C11": "no-progress termination",
    "C12": "adaptive routing: lightweight vs full multi-agent path",
}
assert not set(RESERVED) & set(CONFIGS), "reserved IDs must not collide with runnable configs"
