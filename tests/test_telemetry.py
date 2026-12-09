"""Telemetry is off unless a collector is open, and it follows graph nodes into worker threads."""

from agent import loop, telemetry
from agent.contract import Result
from agent.graph.graph import build_graph
from agent.loop import ModelTurn, ScriptedModel, Tool, ToolCall, run_tool_loop


def test_nothing_recorded_without_a_collector():
    telemetry.record_call(model="m", seconds=1.0)
    with telemetry.collect() as run:
        pass
    assert run.calls == [] and run.tools == []


def test_tool_calls_are_recorded_with_component():
    tool = Tool("add", "add", {"type": "object", "properties": {}}, lambda **kw: {"value": 3})
    model = ScriptedModel([ModelTurn((ToolCall("add", {}),)), ModelTurn(text="3")])
    with telemetry.collect() as run, telemetry.component("quant"):
        run_tool_loop("s", "u", [tool], model)
    assert [(t["component"], t["name"], t["error"]) for t in run.tools] == [("quant", "add", None)]
    assert run.tools[0]["seconds"] >= 0


def test_graph_nodes_tag_parallel_agents(monkeypatch):
    monkeypatch.setenv("VALIDATOR_JUDGE", "off")
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")

    def handler(name):
        def handle(request):
            telemetry.record_tool(name=f"t_{name}", arguments={}, error=None, seconds=0.0, preview=None)
            return Result(f"{name} ok", (), (), (), ())
        return handle

    agents = ("fundamental", "macro", "quant")
    plan = {"plan": [{"agent": a, "question": "q", "tickers": []} for a in agents], "reply": None, "feedback": []}
    graph = build_graph(coordinate=lambda state: plan, handlers={a: handler(a) for a in agents})
    with telemetry.collect() as run:
        graph.invoke({"question": "q", "tickers": []})
    assert {(t["component"], t["name"]) for t in run.tools} == {(a, f"t_{a}") for a in agents}
    assert {"coordinator", "validator", "compiler", *agents} <= {n["component"] for n in run.nodes}


def test_component_configuration_can_change_model(monkeypatch):
    # Restored Dec 2026 (eval fairness fixes): configs C3 and judge J1 need a per-component model.
    # PR #29 had pinned every component to OPENAI_MODEL; with no <COMPONENT>_MODEL set nothing changes.
    monkeypatch.setenv("OPENAI_API_KEY", "default-key")
    monkeypatch.setenv("OTHER_KEY", "other-key")
    default = loop.live_model()
    assert default._model == loop.OPENAI_MODEL
    monkeypatch.setenv("VALIDATOR_MODEL", "judge-model")
    monkeypatch.setenv("VALIDATOR_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("VALIDATOR_API_KEY_ENV", "OTHER_KEY")
    with telemetry.component("validator"):
        judge = loop.live_model()
    assert (judge._model, judge._key, judge._url) == ("judge-model", "other-key", "https://example.test/v1/chat/completions")
    assert loop.live_model()._model == loop.OPENAI_MODEL  # other components unchanged
