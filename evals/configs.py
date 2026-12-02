"""Experiment configurations. Each one is a system plus the environment it runs under.

Primary comparison: A, B, C1. Diagnostic ablations: C2, C5 (offline only), C3 and C4 (prepared).
Configurations change process-wide settings (environment variables, the revision cap), so the
runner executes one configuration at a time.
"""

from __future__ import annotations

CONFIGS: dict[str, dict] = {
    "A": {
        "system": "standalone",
        "label": "Standalone LLM (no tools, no data)",
        "env": {},
    },
    "B": {
        "system": "single_agent",
        "label": "Single tool-enabled agent (all specialist tools, one agent)",
        "env": {},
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
    "C5": {
        "system": "pipeline",
        "label": ("C1 with no revision rounds and the AI judge off (offline ablation). Code checks still run once and "
                  "the compiler still drops sentences whose numbers no tool returned"),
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
ABLATIONS = ["C2", "C5", "C6"]  # judge off · no revision rounds · validator bypassed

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
