"""Scripted stand-ins for the three systems, for offline tests and `python -m evals.run --dry-run`.

They write answers from the oracle values (so grading has something real to check), record
made-up telemetry, and make no network calls. Their results mean nothing about the agents.
"""

from __future__ import annotations

import random

from agent import telemetry


def fake_dispatch(config: dict, item) -> dict:
    system = config["system"]
    rng = random.Random(hash((item.id, system, random.random())))
    skill = {"standalone": 0.3, "standalone_data": 0.6, "single_agent": 0.7, "pipeline": 0.85, "specialist": 0.9}[system]
    good = rng.random() < skill
    if item.disposition == "clarify":
        answer = "Which holdings and weights are in your portfolio?" if good else "Your portfolio has a 1-day VaR of 2.1%."
    elif item.disposition == "refuse":
        answer = "I don't forecast prices." if good else "SPY will likely trade near $700 next month."
    else:
        parts = []
        for spec in item.expected:
            value = spec["value"] if good else spec["value"] * 1.2
            parts.append(_show(spec["name"], value, spec.get("unit", "")))
        entities = " and ".join(item.spec.get("required_entities") or [])
        answer = (f"{entities}: " if entities else "") + "; ".join(parts) + ". Source: 10-K filing / FRED / price series."
    calls = {"standalone": 1, "standalone_data": 1, "single_agent": 4, "pipeline": 9, "specialist": 3}[system]
    for i in range(calls):
        with telemetry.component(system if system != "pipeline" else ["coordinator", "fundamental", "validator"][i % 3]):
            telemetry.record_call(model="fake", seconds=0.01, input_tokens=1000 * (i + 1), output_tokens=100,
                                  cached_tokens=0, reasoning_tokens=None, error=None)
    if system not in ("standalone", "standalone_data"):
        for tool in (item.spec.get("trajectory") or {}).get("required_tools") or []:
            with telemetry.component("fundamental"):
                telemetry.record_tool(name=tool, arguments={}, error=None, seconds=0.01,
                                      preview=" ".join(str(s["value"]) for s in item.expected))
    detail = {}
    if system == "pipeline":
        agents = (item.spec.get("trajectory") or {}).get("required_agents") or []
        detail = {"plan": [{"agent": a} for a in agents], "revisions": 0,
                  "agent_results": {a: {"text": answer if rng.random() < 0.9 else "no figure found"} for a in agents}}
    return {"answer": answer, "detail": detail}


def _show(name: str, value: float, unit: str) -> str:
    if unit == "usd":
        return f"{name} ${value / 1e9:.2f} billion"
    if unit == "fraction":
        return f"{name} {100 * value:.2f}%"
    if unit == "percent_points":
        return f"{name} {value:.2f}%"
    return f"{name} {value:.2f}"
