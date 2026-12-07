"""The three architectures under evaluation, behind one function signature.

    run_system(config, question, as_of) -> {"answer": str, "detail": {...}}

A  standalone    one model call, no tools, no data
A2 standalone_data  one model call, no tools, the question's raw data pasted into the prompt
S  specialist    one specialist agent given a well-formed request (component evaluation)
B  single_agent  one tool-calling agent holding the union of the three specialists' tools
C* pipeline      the LangGraph pipeline (coordinator, three specialists, validator, compiler)

Fairness controls (see evals/README.md): same model unless a config overrides one component,
same user question and as_of date, same answer requirements (ANSWER_RULES), same policy on
forecasts, missing inputs and opinions (POLICY). B's instructions are the specialists' own
prompts plus the coordinator's investment-review playbook, so B gets no extra know-how.
Unavoidable differences: B's step limit is 3x a specialist's (it does three agents' work);
B's combined prompt is new text and is a possible confounder.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from agent import telemetry
from agent.loop import LIMIT, Tool, live_model, run_tool_loop

ROOT = Path(__file__).resolve().parents[1]

POLICY = """Policy:
- Answer finance questions only (markets, companies, filings, instruments, portfolios, accounting, the economy). Otherwise say you only answer finance questions.
- Do not forecast prices, returns or rates, and do not give price targets. Say you do not forecast.
- If the answer depends on something only the user can supply (their holdings, weights, a period), ask one short question for it instead of assuming.
- Do not tell the user to buy or sell. Label any judgment as an opinion."""

ANSWER_RULES = """Answer requirements:
- Open with the direct answer in one or two sentences, then the supporting points.
- Keep it under 200 words.
- State each figure with its date or period and say where it comes from.
- Do not invent figures. If you cannot verify something, say so."""

STANDALONE_SYSTEM = f"""You are a financial assistant. You have no tools, no internet access and no data feed: answer only from what you know.
The user's as_of date is the date the question is asked. You cannot see data from that date unless you already know it; say so when it matters, and do not present a remembered figure as current or verified.

{POLICY}

{ANSWER_RULES}"""

STANDALONE_DATA_SYSTEM = f"""You are a financial assistant. You have no tools and no internet access. The user's message includes data
extracted from a local frozen snapshot (company 10-K facts, adjusted daily closes, FRED observations as known on the
as_of date, filing excerpts). Use only that data for figures: pick the right values and do any arithmetic yourself.
If the data does not contain what the question needs, say so instead of using a remembered figure.

{POLICY}

{ANSWER_RULES}"""

_SINGLE_HEADER = f"""You are a financial assistant with tools over local data: company filings, economic series and market prices.
Call a tool for every figure you state. Do not answer a figure from memory.
The sections below were written for three separate specialists. You hold all of their tools. Where a section says a figure belongs to another agent, or tells you to call report_gap for a price, a macro series or portfolio math, fetch it yourself with the matching tool instead. Use report_gap only for user_input (something only the user can supply) or not_disclosed.

{POLICY}

{ANSWER_RULES}"""


def prompt_hashes() -> dict[str, str]:
    files = {
        "coordinator": ROOT / "agent/coordinator/prompt.md",
        "playbook": ROOT / "agent/coordinator/investment_review_playbook.md",
        "fundamental": ROOT / "agent/fundamental/prompt.md",
        "macro": ROOT / "agent/macro/prompt.md",
        "quant": ROOT / "agent/quant/prompt.md",
        "validator": ROOT / "agent/graph/validator_prompt.md",
        "compiler": ROOT / "agent/graph/compiler_prompt.md",
    }
    out = {name: _hash(path.read_text()) for name, path in files.items() if path.is_file()}
    out["standalone"] = _hash(STANDALONE_SYSTEM)
    out["standalone_data"] = _hash(STANDALONE_DATA_SYSTEM)
    out["single_agent"] = _hash(single_agent_prompt())
    return out


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


# ---------------------------------------------------------------- A: standalone LLM

def run_standalone(question: str, as_of: str, model=None) -> dict:
    with telemetry.component("standalone"):
        chat = model or live_model()
        turn = chat.complete(
            [{"role": "system", "content": STANDALONE_SYSTEM},
             {"role": "user", "content": f"Question: {question}\nas_of: {as_of}"}],
            [],
        )
    return {"answer": (turn.text or "").strip(), "detail": {}}


def run_standalone_data(question: str, as_of: str, data: str, model=None) -> dict:
    """A2: one model call, no tools, with the question's raw data in the prompt (evals/context.py)."""
    with telemetry.component("standalone"):
        chat = model or live_model()
        turn = chat.complete(
            [{"role": "system", "content": STANDALONE_DATA_SYSTEM},
             {"role": "user", "content": f"Question: {question}\nas_of: {as_of}\n\nData:\n{data}"}],
            [],
        )
    return {"answer": (turn.text or "").strip(), "detail": {"data_chars": len(data)}}


# ---------------------------------------------------------------- B: single tool-enabled agent

def single_agent_prompt() -> str:
    sections = [
        ("Filing tools (from the fundamental specialist's instructions)", ROOT / "agent/fundamental/prompt.md"),
        ("Economic-series tools (from the macro specialist's instructions)", ROOT / "agent/macro/prompt.md"),
        ("Market and portfolio tools (from the quant specialist's instructions)", ROOT / "agent/quant/prompt.md"),
        ("Investment review playbook (from the coordinator)", ROOT / "agent/coordinator/investment_review_playbook.md"),
    ]
    body = [_SINGLE_HEADER]
    for title, path in sections:
        if path.is_file():
            body.append(f"## {title}\n\n{path.read_text()}")
    return "\n\n".join(body)


def universe() -> tuple[str, ...]:
    """Every ticker any specialist can serve: filers plus priced instruments."""
    filers = pd.read_parquet(ROOT / "data/fundamentals/filings.parquet")["ticker"].dropna().unique().tolist()
    priced = pd.read_parquet(ROOT / "data/quant/prices.parquet", columns=["ticker"])["ticker"].unique().tolist()
    return tuple(sorted(set(filers) | set(priced)))


def single_agent_tools(as_of: str) -> list[Tool]:
    from agent.fundamental.handle import _tools as fundamental_tools
    from agent.fundamental.tools.report_gap import report_gap
    from agent.macro.handle import tools as macro_tools
    from agent.quant.handle import tools as quant_tools

    allowed = universe()
    tools = [*fundamental_tools(allowed, as_of, None, None), *macro_tools(as_of), *quant_tools(allowed, as_of)]
    tools = [tool for tool in tools if tool.name != "report_gap"]
    gap = Tool(
        "report_gap",
        "Record something only the user can supply (kind user_input) or a figure the data does not disclose (kind not_disclosed).",
        {"type": "object", "properties": {"kind": {"type": "string", "enum": ["user_input", "not_disclosed"]},
                                          "name": {"type": "string"}}, "required": ["kind", "name"]},
        report_gap,
    )
    names = [tool.name for tool in tools]
    assert len(names) == len(set(names)), f"duplicate tool names: {names}"
    return [*tools, gap]


def run_single_agent(question: str, as_of: str, model=None) -> dict:
    with telemetry.component("single_agent"):
        outcome = run_tool_loop(
            single_agent_prompt(),
            f"Question: {question}\nas_of: {as_of}",
            single_agent_tools(as_of),
            model or live_model(),
            limit=3 * LIMIT,
        )
    return {"answer": outcome.text, "detail": {"unverified_numbers": list(outcome.unverified)}}


# ---------------------------------------------------------------- S: one specialist, standalone

def run_specialist(agent: str, question: str, tickers: list[str], as_of: str, handler=None) -> dict:
    """A correctly constructed Request sent straight to one agent's handle() (no coordinator, validator or compiler)."""
    from agent.contract import Request
    from agent.graph.nodes import default_handlers, result_dict

    handle = handler or default_handlers()[agent]
    with telemetry.component(agent):
        result = handle(Request(question, tuple(tickers), as_of))
    return {"answer": result.text, "detail": {"agent": agent, "result": _slim(result_dict(result))}}


# ---------------------------------------------------------------- C: multi-agent pipeline

def run_pipeline(question: str, as_of: str, max_revisions: int | None = None, graph=None) -> dict:
    """One fresh run of the LangGraph pipeline (new state, no thread memory)."""
    from agent.graph import validator as validator_module
    from agent.graph.graph import build_graph

    original = validator_module.MAX_REVISIONS
    if max_revisions is not None:  # offline ablation only (C5); restored afterwards
        validator_module.MAX_REVISIONS = max_revisions
    try:
        graph = graph or build_graph()
        state = graph.invoke({"question": question, "tickers": [], "as_of": as_of, "revisions": 0})
    finally:
        validator_module.MAX_REVISIONS = original
    results = state.get("results") or {}
    return {
        "answer": state.get("answer") or state.get("reply") or "",
        "detail": {
            "plan": state.get("plan") or [],
            "reply": state.get("reply"),
            "revisions": (state.get("validation") or {}).get("revisions"),
            "validation": state.get("validation") or {},
            "agent_results": {name: _slim(result) for name, result in results.items()},
        },
    }


def _slim(result) -> dict:
    if not isinstance(result, dict):
        return {}
    return {
        "text": result.get("text"),
        "rows": list(result.get("rows") or [])[:50],
        "citations": list(result.get("citations") or [])[:50],
        "gaps": list(result.get("gaps") or []),
        "n_passages": len(result.get("passages") or []),
    }
