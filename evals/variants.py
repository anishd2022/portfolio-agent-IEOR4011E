"""Pipeline variants for offline experiments. Production code is never changed here.

A configuration in evals/configs.py may name a builder with "graph": "evals.variants:<function>". The runner calls
it for every trial and runs the returned compiled graph, so a new architecture variant is one function here plus one
config entry: no change to the runner, graders, metrics or reports.

Implemented
    build_bypass_validation   C6: the validator node passes everything straight to the compiler

Proposed, not implemented (see findings/architecture_experiments.md; build after the CA review)
    C7  conditional AI validation         C8  direct return of a verified single-specialist answer
    C9  conditional compilation           C10 upfront dependency planning
    C11 no-progress termination           C12 adaptive routing (lightweight vs full path)
"""

from __future__ import annotations


def build_bypass_validation():
    """C6. No validator checks, no AI judge, no revision rounds: agents -> compiler.

    Kept as is: the coordinator, the agents and the compiler. Note the compiler still drops sentences whose numbers no
    tool returned and re-checks its own draft, so C6 removes the validator node, not every number check.
    """
    from agent.graph.graph import build_graph

    def passthrough(state):
        return {"feedback": [], "validation": {"bypassed": True, "rounds": [], "checks": [], "revisions": 0,
                                               "verdict": "bypassed", "notes": []}}

    return build_graph(validate=passthrough)


def resolve(spec: str):
    """'module:function' -> the function."""
    import importlib

    module, _, name = spec.partition(":")
    return getattr(importlib.import_module(module), name)
