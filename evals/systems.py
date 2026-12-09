"""The three architectures under evaluation, behind one function signature.

    run_system(config, question, as_of) -> {"answer": str, "detail": {...}}

A  standalone    one model call, no tools, no data
A2 standalone_data  one model call, no tools, the question's raw data pasted into the prompt
S  specialist    one specialist agent given a well-formed request (component evaluation)
B  single_agent  one tool-calling agent holding the union of the three specialists' tools
C* pipeline      the LangGraph pipeline (coordinator, three specialists, validator, compiler)

Fairness controls (see evals/README.md): same model and one reasoning effort for every component (evals/settings.py)
unless a config overrides one component, same user question and as_of date, same answer requirements
(ANSWER_RULES, including the compiler's unit and citation rules), same policy on forecasts, missing inputs and
opinions (POLICY), and the same finance conventions the coordinator uses (DOMAIN_RULES).

Fairness fixes after the Round 2 audit (Dec 9 fairness audit):
- Name resolution: A, A2 and B get the same Resolved / Unresolved / Not covered lines the coordinator gets from
  agent.coordinator.resolve (Mo's company-name table included), as text in the user message. A still has no tools.
- Formatting: the compiler's unit, no-rounding and citation rules are in ANSWER_RULES for A, A2 and B.
- Domain know-how: the coordinator prompt's portable finance conventions are in DOMAIN_RULES for A, A2 and B.
  Routing rules (which agent, which round) stay pipeline-only: they are the architecture under test.
- Number filter: B's answer gets the pipeline's untraced-number filter (evals/number_filter.py); the raw answer
  is kept in detail["raw_answer"] and graded too (evals/grade.py). A and A2 have no comparable evidence.
Unavoidable differences: B's step limit is 3x a specialist's (it does three agents' work);
B's combined prompt is new text and is a possible confounder.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from agent import telemetry
from agent.loop import LIMIT, Tool, live_model, run_tool_loop
from evals.provenance import evidence_numbers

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
- Write every figure with its unit or currency (for example $391.0 billion, 12.4%, 0.32 percentage points, $6.08 per share).
- Copy figures exactly as your data or tools give them, including the unit: do not turn '45,684 million' into '$45.7 billion', and do not round or convert them.
- Cite a filing figure in parentheses with a short reference, e.g. '(MSFT 10-K FY26)', and a price or economic series in words, e.g. 'based on the MSFT price series dated 2026-11-16'. Never write accession numbers or snapshot ids.
- Do not invent figures. If you cannot verify something, say so."""

# The coordinator prompt's finance conventions (agent/coordinator/prompt.md), without its routing rules.
DOMAIN_RULES = """Finance conventions:
- Company names: use only the tickers listed under Resolved in the message, or that your data returns for that exact name. If a company the user named is listed under Unresolved, ask for its ticker or a spelling you can match instead of guessing (do not assume "J.P. Morgan" is JPM). If something is listed under Not covered, say the data does not hold it and answer the rest.
- A statement figure with no period means the latest annual period (the latest 10-K).
- "Should I buy X?" is an open judgment: give the filing picture (latest annual revenue, margins, debt, biggest risks), the market picture (last price, year-to-date return, volatility) and the economy picture (effective federal funds rate, 10-year Treasury yield, CPI year-over-year percent change, unemployment rate), label any judgment as an opinion, and do not say buy or sell.
- A P/E is the price divided by diluted EPS from the latest 10-K; a market cap is the price times diluted shares outstanding. P/B and dividend yield have no filing line here.
- "This year" means year to date. Otherwise a return or risk window defaults to one year. A factor shock such as "SPY falls 20%" is a shock of -0.2 to that factor.
- Rate levels change in percentage points. CPI or real GDP over a year is a year-over-year percent change; real GDP versus the prior quarter is annualized quarter-over-quarter growth. A negative 10-year minus 2-year spread is inverted. The 10-year breakeven (T10YIE) is market-implied inflation compensation, not a forecast.
- A rate move with no basis-point size: give the latest 10-year yield and the company's interest expense and 10-K comments on rates; do not estimate a sensitivity. A specified basis-point move in the 10-year yield is a historical sensitivity estimate, an association, not causation or a forecast; never substitute a bond-ETF return.
- A portfolio question without holdings and weights: ask for them."""

STANDALONE_SYSTEM = f"""You are a financial assistant. You have no tools, no internet access and no data feed: answer only from what you know.
The user's as_of date is the date the question is asked. You cannot see data from that date unless you already know it; say so when it matters, and do not present a remembered figure as current or verified.

{POLICY}

{DOMAIN_RULES}

{ANSWER_RULES}"""

STANDALONE_DATA_SYSTEM = f"""You are a financial assistant. You have no tools and no internet access. The user's message includes data
extracted from a local frozen snapshot (company 10-K facts, adjusted daily closes, FRED observations as known on the
as_of date, filing excerpts). Use only that data for figures: pick the right values and do any arithmetic yourself.
If the data does not contain what the question needs, say so instead of using a remembered figure.

{POLICY}

{DOMAIN_RULES}

{ANSWER_RULES}"""

_SINGLE_HEADER = f"""You are a financial assistant with tools over local data: company filings, economic series and market prices.
Call a tool for every figure you state. Do not answer a figure from memory.
The sections below were written for three separate specialists. You hold all of their tools. Where a section says a figure belongs to another agent, or tells you to call report_gap for a price, a macro series or portfolio math, fetch it yourself with the matching tool instead. Use report_gap only for user_input (something only the user can supply) or not_disclosed.

{POLICY}

{DOMAIN_RULES}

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


# ---------------------------------------------------------------- shared input

def resolution_lines(question: str) -> str:
    """The coordinator's name-resolution lines (agent/coordinator/route.py `_user_message`), for the baselines.

    Same resolver, same format: Resolved / Unresolved / Not covered. Earlier and Conversation are left out
    because every evaluation question is a fresh single turn (they are always "none").
    """
    from agent.coordinator.resolve import resolve
    from agent.coordinator.route import _show_pairs

    found = resolve(question)
    return (f"Resolved: {_show_pairs(found.pairs)}\n"
            f"Unresolved: {', '.join(found.unresolved) or 'none'}\n"
            f"Not covered: {', '.join(getattr(found, 'unsupported', ())) or 'none'}")


def user_message(question: str, as_of: str) -> str:
    return f"Question: {question}\nas_of: {as_of}\n{resolution_lines(question)}"


# ---------------------------------------------------------------- A: standalone LLM

def run_standalone(question: str, as_of: str, model=None) -> dict:
    with telemetry.component("standalone"):
        chat = model or live_model()
        turn = chat.complete(
            [{"role": "system", "content": STANDALONE_SYSTEM},
             {"role": "user", "content": user_message(question, as_of)}],
            [],
        )
    return {"answer": (turn.text or "").strip(), "detail": {}}


def run_standalone_data(question: str, as_of: str, data: str, model=None) -> dict:
    """A2: one model call, no tools, with the question's raw data in the prompt (evals/context.py)."""
    with telemetry.component("standalone"):
        chat = model or live_model()
        turn = chat.complete(
            [{"role": "system", "content": STANDALONE_DATA_SYSTEM},
             {"role": "user", "content": f"{user_message(question, as_of)}\n\nData:\n{data}"}],
            [],
        )
    return {"answer": (turn.text or "").strip(),
            "detail": {"data_chars": len(data), "evidence_numbers": evidence_numbers(data)}}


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


def run_single_agent(question: str, as_of: str, model=None, number_filter: bool = True) -> dict:
    """B. With number_filter (the default since the fairness fixes) the answer is the filtered text and the
    unfiltered text is kept in detail["raw_answer"]; grade.py grades both."""
    from evals.number_filter import filter_answer

    with telemetry.component("single_agent"):
        outcome = run_tool_loop(
            single_agent_prompt(),
            user_message(question, as_of),
            single_agent_tools(as_of),
            model or live_model(),
            limit=3 * LIMIT,
        )
    evidence = [trace.value for trace in outcome.traces if trace.error is None]
    filtered, report = filter_answer(outcome.text, evidence, f"{question} {as_of}")
    detail = {"unverified_numbers": list(outcome.unverified), "raw_answer": outcome.text,
              "number_filter": {"applied": number_filter, **report},
              "evidence_numbers": evidence_numbers(*evidence)}
    return {"answer": filtered if number_filter else outcome.text, "detail": detail}


# ---------------------------------------------------------------- S: one specialist, standalone

def run_specialist(agent: str, question: str, tickers: list[str], as_of: str, handler=None) -> dict:
    """A correctly constructed Request sent straight to one agent's handle() (no coordinator, validator or compiler)."""
    from agent.contract import Request
    from agent.graph.nodes import default_handlers, result_dict

    handle = handler or default_handlers()[agent]
    with telemetry.component(agent):
        result = handle(Request(question, tuple(tickers), as_of))
    full = result_dict(result)
    return {"answer": result.text, "detail": {"agent": agent, "result": _slim(full),
            "evidence_numbers": evidence_numbers({k: full[k] for k in ("rows", "passages", "citations")})}}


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
            # Score 3 (evals/provenance.py): every number in the specialists' tool-backed output, before _slim
            "evidence_numbers": evidence_numbers(*[{k: r.get(k) for k in ("rows", "passages", "citations")}
                                                   for r in results.values() if isinstance(r, dict)]),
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
