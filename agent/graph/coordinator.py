"""PLACEHOLDER coordinator. Anish replaces this file on the `coordinator` branch.

The real coordinator keeps the same signature and return shape:

    coordinate(state) -> {"plan": [Task, ...]}      route to one or more subagents
    coordinate(state) -> {"reply": "..."}           refuse, or ask the user a clarifying question

On a revision round, state["feedback"] lists the gaps the validator wants filled.
The design agreed on 13 Nov is in plans/graph.md.

This placeholder makes no model call: it sends the whole question, unchanged, to every
subagent, with whatever tickers the user passed in.
"""

from __future__ import annotations

from agent.graph.state import AGENTS, PipelineState


def coordinate(state: PipelineState) -> dict:
    question = state["question"]
    tickers = list(state.get("tickers") or [])
    plan = [{"agent": name, "question": question, "tickers": tickers} for name in AGENTS]
    return {"plan": plan, "reply": None, "feedback": []}
