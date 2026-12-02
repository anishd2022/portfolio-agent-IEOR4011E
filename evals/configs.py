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
    "C1": {
        "system": "pipeline",
        "label": "Multi-agent pipeline, as built",
        "env": {},
    },
    "C2": {
        "system": "pipeline",
        "label": "Pipeline with the validator's AI content judge off (deterministic checks kept)",
        "env": {"VALIDATOR_JUDGE": "off"},
    },
    "C5": {
        "system": "pipeline",
        "label": "Pipeline with no validation loop (judge off, 0 revision rounds); offline ablation only",
        "env": {"VALIDATOR_JUDGE": "off"},
        "max_revisions": 0,
    },
    "C3": {
        "system": "pipeline",
        "label": "Pipeline with a cross-family runtime validator (needs a second provider's key)",
        # Fill these three in .env (never in this file) and run with --configs C3:
        #   VALIDATOR_MODEL=<model name>  VALIDATOR_BASE_URL=<OpenAI-compatible endpoint>
        #   VALIDATOR_API_KEY_ENV=<name of the env variable holding that provider's key>
        "env": {},
        "requires_env": ["VALIDATOR_MODEL", "VALIDATOR_BASE_URL", "VALIDATOR_API_KEY_ENV"],
    },
}

PRIMARY = ["A", "B", "C1"]
