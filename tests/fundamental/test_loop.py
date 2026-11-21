"""The tool loop stops at eight calls and records numbers no tool returned."""

import pytest

from agent.loop import (
    OPENAI_BASE_URL,
    OPENAI_MODEL,
    LoopResult,
    ModelTurn,
    ScriptedModel,
    Tool,
    ToolCall,
    unknown_numbers,
    live_model,
    run_tool_loop,
)


def test_a_number_missing_from_the_tool_is_listed_not_shown():
    found = unknown_numbers(
        "Revenue is 478,834,000,000 and the guess is 123456789.",
        [{"value": 478834000000}],
    )
    assert found == ("123456789",)


@pytest.mark.parametrize(
    "text",
    [
        "Revenue was 47 billion.",
        "Revenue was $47,000 million.",
        "Revenue was $47.0B.",
        "Revenue was 47000000000.",
        "Gross margin was 46.91%.",
    ],
)
def test_a_number_in_another_unit_or_as_a_percent_is_the_same_value(text):
    assert unknown_numbers(text, [{"value": 47000000000.0}, {"value": 0.4691}]) == ()


def test_a_number_rounded_to_its_shown_decimals_is_traced_and_a_wrong_one_is_not():
    records = [{"value": 45684000000.0}, {"value": 0.487856}, {"display": "11.24%"}]
    assert unknown_numbers("Revenue was $45.7 billion and the margin 48.8%.", records) == ()
    assert unknown_numbers("SPY returned 12%.", records) == ("12",)
    assert unknown_numbers("Revenue was 46 billion.", [{"value": 47000000000.0}]) == ("46",)


def test_the_answer_text_is_unchanged_and_unverified_numbers_are_recorded():
    model = ScriptedModel([
        ModelTurn(tool_calls=(ToolCall("ping", {}),)),
        ModelTurn(text="The tool said 42 and I guess 7."),
    ])
    tool = Tool("ping", "", {"type": "object", "properties": {}}, lambda: {"n": 42})
    result = run_tool_loop("s", "u", [tool], model)
    assert result.text == "The tool said 42 and I guess 7."
    assert "[unverified]" not in result.text
    assert result.unverified == ("7",)


def test_the_ninth_call_is_not_run():
    ran = []

    def ping():
        ran.append(1)
        return {"n": len(ran)}

    turns = [ModelTurn(tool_calls=(ToolCall("ping", {}),)) for _ in range(8)]
    model = ScriptedModel(turns + [ModelTurn(text="The count reached 8.")])
    result = run_tool_loop(
        "system",
        "user",
        [Tool("ping", "count", {"type": "object", "properties": {}}, ping)],
        model,
    )
    assert isinstance(result, LoopResult)
    assert len(ran) == 8
    assert result.text == "The count reached 8."
    assert "tool call limit is reached" in model.seen[-1][-1]["content"]


def test_calls_past_the_limit_in_one_turn_are_answered_not_run():
    ran = []
    calls = tuple(ToolCall("ping", {}, id=f"c{i}") for i in range(10))
    model = ScriptedModel([ModelTurn(tool_calls=calls), ModelTurn(text="Done.")])
    tool = Tool("ping", "count", {"type": "object", "properties": {}}, lambda: ran.append(1) or {"n": len(ran)})
    result = run_tool_loop("system", "user", [tool], model)
    assert len(ran) == 8
    assert result.text == "Done."
    replies = [m for m in model.seen[-1] if m.get("role") == "tool"]
    assert len(replies) == 10
    assert all("not run" in m["content"] for m in replies[8:])


def test_live_model_is_refused_without_the_env(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("agent.loop._env_file", lambda: tmp_path / "missing.env")
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        live_model()


def test_the_openai_key_is_the_only_setting(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("agent.loop._env_file", lambda: tmp_path / "missing.env")
    model = live_model()
    assert model._model == OPENAI_MODEL
    assert model._url == OPENAI_BASE_URL + "/chat/completions"


def test_a_strict_tool_is_marked_and_turns_off_parallel_calls(monkeypatch):
    import agent.loop as loop

    sent = {}

    def fake_post(url, body, key):
        sent.update(body)
        return {"choices": [{"message": {"content": "done"}}]}

    monkeypatch.setattr(loop, "_post", fake_post)
    model = loop._CompatibleModel("k", "m", "https://example.invalid")
    strict = loop.Tool("a", "", {"type": "object", "properties": {}, "required": [], "additionalProperties": False}, lambda: 1, strict=True)
    loose = loop.Tool("b", "", {"type": "object", "properties": {}}, lambda: 1)
    model.complete([], [loop._schema(strict), loop._schema(loose)])
    assert sent["tools"][0]["function"]["strict"] is True
    assert "strict" not in sent["tools"][1]["function"]
    assert sent["parallel_tool_calls"] is False

    sent.clear()
    model.complete([], [loop._schema(loose)])
    assert "parallel_tool_calls" not in sent
