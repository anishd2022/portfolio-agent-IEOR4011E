"""Tool-calling loop shared by the subagents.

The model chooses a tool. This module runs that tool and asks again.
It stops when the model returns a final message, or after eight tool calls.
Rows are copied from the tool returns by the caller. A number in the model's
text that does not appear in those returns is listed in LoopResult.unverified.
The text itself is not changed.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import certifi

from agent import telemetry

LIMIT = 8
OPENAI_MODEL = "gpt-5.6-luna"
OPENAI_BASE_URL = "https://api.openai.com/v1"
OPENAI_REASONING_EFFORT = "medium"
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# A number in answer text with its scale word or suffix and an optional percent sign:
# "47 billion", "$47.0B", "45,684 million", "48.8%". A one-letter suffix must touch the digits.
_QUANTITY = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?i:(trillion|billion|million|thousand|tn|bn|mn))\b|([TBMK])\b)?"
    r"(\s*(?:%|(?i:percent)\b))?"
)
_SCALES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6,
           "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12, "t": 1e12}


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
    # Numbers in text that no tool returned. Kept out of the answer; for checks.
    unverified: tuple[str, ...] = ()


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
            return _finish(turn.text, traces)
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
        for position, call in enumerate(calls):
            if executed >= limit:
                for skipped in calls[position:]:  # every tool call needs a reply before the next turn
                    messages.append({
                        "role": "tool",
                        "tool_call_id": skipped.id,
                        "content": _payload({"error": "not run: the tool call limit was reached"}),
                    })
                return _last_word(model, messages, traces)
            started = time.perf_counter()
            trace = _execute(by_name, call)
            telemetry.record_tool(
                name=trace.name,
                arguments=trace.arguments,
                error=trace.error,
                seconds=time.perf_counter() - started,
                preview=_payload(trace.value)[:2000] if trace.error is None else None,
            )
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
            return _last_word(model, messages, traces)


def _last_word(model, messages: list[dict], traces: list[Trace]) -> LoopResult:
    """The call limit was hit: ask once more, with no tools, for the answer from the results so far.

    Without this the loop ended on a tool-call turn and the agent's text was empty.
    """
    messages.append({
        "role": "user",
        "content": "The tool call limit is reached. Answer now from the tool results above, without calling tools.",
    })
    try:
        turn = model.complete(messages, [])
    except Exception:  # a failed last call leaves the text empty, as before
        return _finish(None, traces)
    return _finish(turn.text, traces)


def unknown_numbers(text: str, records: object) -> tuple[str, ...]:
    """The numbers in text that no tool returned, in order of appearance.

    Values are compared, not strings: "47 billion" and "$47.0B" match 47000000000, and "48.8%"
    matches a ratio stored as 0.487856. A number may be rounded to the decimals it shows
    ("45.7 billion" for 45,684,000,000), but "12%" does not match 11.24%.
    """
    values = {abs(float(token.replace(",", ""))) for token in _NUMBER.findall(_payload(records))}
    unknown = []
    for match in _QUANTITY.finditer(text):
        number, word, letter, percent = match.groups()
        scale = _SCALES[(word or letter).lower()] if (word or letter) else None
        if not _traced(number, scale, bool(percent), values):
            unknown.append(number)
    return tuple(unknown)


def _traced(number: str, scale: float | None, percent: bool, values: set[float]) -> bool:
    """True if some tool value, written in this number's unit, rounds to it."""
    shown = float(number.replace(",", ""))
    decimals = len(number.split(".")[1]) if "." in number else 0
    tolerance = 0.5 * 10 ** -decimals + 1e-9 * max(1.0, shown)
    units = [1.0]  # a tool may already return the shown form ("11.24%", "45.7")
    if scale:
        units.append(scale)
    if percent:
        units.append(0.01)  # a ratio stored as a fraction
    return any(abs(value / unit - shown) <= tolerance for value in values for unit in units)


def live_model(component: str | None = None):
    """OpenAI chat completions. The only required setting is OPENAI_API_KEY.

    Every component uses gpt-5.6-luna unless <COMPONENT>_MODEL is set. Reasoning defaults to
    medium, with low reserved for the simple compiler synthesis step; either can be adjusted
    with OPENAI_REASONING_EFFORT or <COMPONENT>_REASONING_EFFORT in .env ("none" is allowed so
    evaluations can reproduce runs made before reasoning was switched on).

    For evaluation experiments a component (the graph node's tag, e.g. "validator" or "judge_alt")
    can use another model or provider through <COMPONENT>_MODEL, <COMPONENT>_BASE_URL and
    <COMPONENT>_API_KEY_ENV (the name of the variable that holds that provider's key). Configs C3
    and judge J1 depend on this.
    """
    _load_env()
    name = (component or telemetry.current_component() or "").upper()
    model = _setting(name, "MODEL") or OPENAI_MODEL
    base_url = _setting(name, "BASE_URL") or OPENAI_BASE_URL
    key_env = _setting(name, "API_KEY_ENV") or "OPENAI_API_KEY"
    key = os.environ.get(key_env, "").strip()
    if not key:
        raise RuntimeError(f"Set {key_env} in .env. The value stays out of the repo.")
    effort = effective_reasoning_effort(name)
    return _CompatibleModel(key, model, base_url, effort)


REASONING_EFFORTS = ("none", "low", "medium")


def effective_reasoning_effort(component: str | None = None) -> str:
    """The reasoning effort live_model() uses for a component (upper-case tag or "")."""
    name = (component or "").upper()
    default_effort = "low" if name == "COMPILER" else OPENAI_REASONING_EFFORT
    effort = (
        _setting(name, "REASONING_EFFORT")
        or os.environ.get("OPENAI_REASONING_EFFORT", "").strip()
        or default_effort
    ).lower()
    if effort not in REASONING_EFFORTS:
        raise RuntimeError(f"Reasoning effort must be one of {', '.join(REASONING_EFFORTS)}.")
    return effort


def _setting(component: str, field: str) -> str:
    if not component:
        return ""
    return os.environ.get(f"{component}_{field}", "").strip()


class _CompatibleModel:
    def __init__(self, key: str, model: str, base_url: str, reasoning_effort: str = "medium"):
        self._key = key
        self._model = model
        self._responses_api = base_url.rstrip("/") == OPENAI_BASE_URL
        self._url = base_url.rstrip("/") + ("/responses" if self._responses_api else "/chat/completions")
        self._reasoning_effort = reasoning_effort

    def complete(self, messages: list[dict], tools: list[dict]) -> ModelTurn:
        if self._responses_api:
            body = {
                "model": self._model,
                "input": _responses_input(messages),
                "reasoning": {"effort": self._reasoning_effort},
            }
            if tools:
                body["tools"] = [_responses_tool(tool) for tool in tools]
            if any(tool.get("function", {}).get("strict") for tool in tools):
                # Strict arguments are only guaranteed one call at a time.
                body["parallel_tool_calls"] = False
        else:
            body = {"model": self._model, "messages": messages}
            if tools:
                body["tools"] = tools
            if any(tool.get("function", {}).get("strict") for tool in tools):
                body["parallel_tool_calls"] = False
        telemetry.before_call()  # a budget guard may refuse the call (evals only; no guard in production)
        started = time.perf_counter()
        try:
            payload = _post(self._url, body, self._key)
        except Exception as exc:
            telemetry.record_call(model=self._model, seconds=time.perf_counter() - started,
                                  error=f"{type(exc).__name__}: {exc}"[:500])
            raise
        usage = payload.get("usage") or {}
        input_details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
        output_details = usage.get("output_tokens_details") or usage.get("completion_tokens_details") or {}
        telemetry.record_call(
            model=payload.get("model") or self._model,
            seconds=time.perf_counter() - started,
            input_tokens=usage.get("input_tokens", usage.get("prompt_tokens")),
            output_tokens=usage.get("output_tokens", usage.get("completion_tokens")),
            cached_tokens=input_details.get("cached_tokens"),
            reasoning_tokens=output_details.get("reasoning_tokens"),
            error=None,
        )
        if self._responses_api:
            return _responses_turn(payload)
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


def _responses_tool(tool: dict) -> dict:
    """Convert a Chat Completions function schema to Responses API format."""
    function = tool.get("function") or {}
    response_tool = {
        "type": "function",
        "name": function.get("name"),
        "description": function.get("description", ""),
        "parameters": function.get("parameters") or {},
    }
    if function.get("strict"):
        response_tool["strict"] = True
    return response_tool


def _responses_input(messages: list[dict]) -> list[dict]:
    """Convert the internal chat transcript to Responses API input items."""
    items: list[dict] = []
    for message in messages:
        role = message.get("role")
        if role == "tool":
            items.append({
                "type": "function_call_output",
                "call_id": message.get("tool_call_id"),
                "output": message.get("content", ""),
            })
            continue
        if role == "assistant" and message.get("tool_calls"):
            if message.get("content"):
                items.append({"role": "assistant", "content": message["content"]})
            for call in message["tool_calls"]:
                function = call.get("function") or {}
                items.append({
                    "type": "function_call",
                    "call_id": call.get("id"),
                    "name": function.get("name"),
                    "arguments": function.get("arguments", "{}"),
                })
            continue
        items.append({"role": role, "content": message.get("content", "")})
    return items


def _responses_turn(payload: dict) -> ModelTurn:
    calls: list[ToolCall] = []
    text_parts: list[str] = []
    for item in payload.get("output") or []:
        if item.get("type") == "function_call":
            raw = item.get("arguments") or "{}"
            try:
                arguments = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                arguments = {}
            calls.append(ToolCall(
                name=item.get("name", ""),
                arguments=arguments if isinstance(arguments, dict) else {},
                id=str(item.get("call_id") or ""),
            ))
        elif item.get("type") == "message":
            for content in item.get("content") or []:
                if content.get("type") == "output_text" and content.get("text"):
                    text_parts.append(content["text"])
    return ModelTurn(tuple(calls), "\n".join(text_parts).strip())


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


def _finish(text: str | None, traces: list[Trace]) -> LoopResult:
    text = (text or "").strip()
    kept = [trace.value for trace in traces if trace.error is None]
    return LoopResult(text, tuple(traces), unknown_numbers(text, kept))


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
