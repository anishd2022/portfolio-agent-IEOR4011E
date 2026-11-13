"""Tool-calling loop shared by the subagents.

The model chooses a tool. This module runs that tool and asks again.
It stops when the model returns a final message, or after eight tool calls.
Rows are copied from the tool returns by the caller. A number in the model's
text that does not appear in those returns is kept but flagged [unverified].
"""

from __future__ import annotations

import json
import os
import re
import ssl
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import certifi

LIMIT = 8
OPENAI_MODEL = "gpt-5.6-terra"
OPENAI_BASE_URL = "https://api.openai.com/v1"
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_NUMBER_WITH_PERCENT = re.compile(r"(" + _NUMBER.pattern + r")(%?)")


@dataclass
class ToolCall:
    name: str
    arguments: dict
    id: str = ""


@dataclass
class ModelTurn:
    tool_calls: tuple[ToolCall, ...] = ()
    text: str = ""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    function: object
    # OpenAI structured outputs: the arguments must match the schema exactly.
    # The schema then lists every property as required and sets
    # additionalProperties to false. Off by default.
    strict: bool = False


@dataclass
class Trace:
    name: str
    arguments: dict
    value: object
    error: str | None = None


@dataclass
class LoopResult:
    text: str
    traces: tuple[Trace, ...] = ()


@dataclass
class ScriptedModel:
    """A model whose replies were written by the test. It does not use the network."""

    turns: list[ModelTurn]
    seen: list = field(default_factory=list)

    def complete(self, messages: list[dict], tools: list[dict]) -> ModelTurn:
        self.seen.append(messages)
        if not self.turns:
            raise AssertionError("the scripted model has no turns left")
        return self.turns.pop(0)


def run_tool_loop(system: str, user: str, tools: list[Tool], model, limit: int = LIMIT) -> LoopResult:
    by_name = {tool.name: tool for tool in tools}
    schemas = [_schema(tool) for tool in tools]
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    traces: list[Trace] = []
    executed = 0
    while True:
        turn = model.complete(messages, schemas)
        if not turn.tool_calls:
            return LoopResult(_clean(turn.text, traces), tuple(traces))
        calls = []
        for index, call in enumerate(turn.tool_calls, start=executed + 1):
            if not call.id:
                call.id = f"call_{index}"
            calls.append(call)
        messages.append(
            {
                "role": "assistant",
                "content": turn.text or None,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments),
                        },
                    }
                    for call in calls
                ],
            }
        )
        for call in calls:
            if executed >= limit:
                return LoopResult(_clean(turn.text, traces), tuple(traces))
            trace = _execute(by_name, call)
            traces.append(trace)
            executed += 1
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": _payload(trace.value if trace.error is None else {"error": trace.error}),
                }
            )
        if executed >= limit:
            return LoopResult(_clean(turn.text, traces), tuple(traces))


UNVERIFIED = "[unverified]"


def flag_unknown_numbers(text: str, records: object) -> str:
    """Mark each number that no tool returned. The number stays in the text."""
    allowed = {_normalize(token) for token in _NUMBER.findall(_payload(records))}

    def mark(match: re.Match) -> str:
        token, percent = match.group(1), match.group(2)
        if _normalize(token) in allowed:
            return match.group(0)
        return f"{token}{percent} {UNVERIFIED}"

    return _NUMBER_WITH_PERCENT.sub(mark, text).strip()


def live_model():
    """OpenAI chat completions. The only setting is OPENAI_API_KEY."""
    _load_env()
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set OPENAI_API_KEY in .env. The value stays out of the repo.")
    return _CompatibleModel(key, OPENAI_MODEL, OPENAI_BASE_URL)


class _CompatibleModel:
    def __init__(self, key: str, model: str, base_url: str):
        self._key = key
        self._model = model
        self._url = base_url + "/chat/completions"

    def complete(self, messages: list[dict], tools: list[dict]) -> ModelTurn:
        body = {
            "model": self._model,
            "messages": messages,
            "tools": tools,
            "reasoning_effort": "none",
        }
        if any(tool.get("function", {}).get("strict") for tool in tools):
            # Strict arguments are only guaranteed one call at a time.
            body["parallel_tool_calls"] = False
        payload = _post(self._url, body, self._key)
        message = payload["choices"][0]["message"]
        calls = []
        for call in message.get("tool_calls") or []:
            raw = call.get("function", {}).get("arguments") or "{}"
            try:
                arguments = json.loads(raw)
            except json.JSONDecodeError:
                arguments = {}
            calls.append(
                ToolCall(
                    name=call.get("function", {}).get("name", ""),
                    arguments=arguments if isinstance(arguments, dict) else {},
                    id=str(call.get("id") or ""),
                )
            )
        return ModelTurn(tuple(calls), message.get("content") or "")


def _execute(by_name: dict, call: ToolCall) -> Trace:
    tool = by_name.get(call.name)
    if tool is None:
        return Trace(call.name, call.arguments, None, error=f"unknown tool: {call.name}")
    try:
        value = tool.function(**call.arguments)
    except Exception as exc:
        return Trace(call.name, call.arguments, None, error=str(exc))
    return Trace(call.name, call.arguments, value, error=None)


def _schema(tool: Tool) -> dict:
    function = {
        "name": tool.name,
        "description": tool.description,
        "parameters": tool.parameters,
    }
    if tool.strict:
        function["strict"] = True
    return {"type": "function", "function": function}


def _clean(text: str, traces: list[Trace]) -> str:
    kept = [trace.value for trace in traces if trace.error is None]
    return flag_unknown_numbers(text or "", kept)


def _payload(value: object) -> str:
    return json.dumps(_shrink(value), default=str)


def _shrink(value: object):
    if isinstance(value, str) and len(value) > 4000:
        return value[:4000] + " ...truncated"
    if isinstance(value, dict):
        return {key: _shrink(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_shrink(item) for item in value]
    return value


def _normalize(token: str) -> str:
    cleaned = token.replace(",", "")
    if "." in cleaned:
        cleaned = cleaned.rstrip("0").rstrip(".")
    return cleaned


def _env_file() -> Path:
    return Path(__file__).resolve().parents[1] / ".env"


def _load_env() -> None:
    path = _env_file()
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, raw = stripped.split("=", 1)
        name = name.strip()
        if name in os.environ and os.environ[name].strip():
            continue
        os.environ[name] = raw.strip().strip('"').strip("'")


def _post(url: str, body: dict, key: str) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, timeout=60, context=context) as response:
        return json.loads(response.read().decode())
