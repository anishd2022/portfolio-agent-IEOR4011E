"""The shared state every node in the graph reads and writes.

This file is the agreement between the pieces. The coordinator, the validator, and the
agent nodes are built by different people, so change a field here only after the team
agrees. Who writes and who reads each field is listed beside it.
"""

from __future__ import annotations

from typing import Annotated, Literal, TypedDict

from agent.contract import Citation, Result

AgentName = Literal["fundamental", "macro", "quant"]
AGENTS: tuple[str, ...] = ("fundamental", "macro", "quant")

# The validator may send work back to the coordinator at most this many times
# before the answer goes to the user and says what is still missing.
MAX_REVISIONS = 2

# Which subagent can fill each gap kind a subagent reports.
# None means no subagent can: ask the user (user_input) or say so (not_disclosed).
GAP_OWNER: dict[str, str | None] = {
    "price": "quant",
    "portfolio_math": "quant",
    "macro_series": "macro",
    "filing": "fundamental",
    "user_input": None,
    "not_disclosed": None,
    "agent_error": None,
}


class Task(TypedDict):
    """One sub-question the coordinator sends to one subagent."""

    agent: AgentName
    question: str
    tickers: list[str]


def merge_results(old: dict[str, Result] | None, new: dict[str, Result] | None) -> dict[str, Result]:
    """Agents run in parallel and each adds its own Result.

    On a revision round, a re-run agent replaces its earlier Result; the others are kept.
    """
    return {**(old or {}), **(new or {})}


class PipelineState(TypedDict, total=False):
    # Written by the user (input).
    question: str                 # read by everyone
    as_of: str | None             # data cut-off date; read by the agent nodes
    tickers: list[str]            # optional hint from the user; read by the coordinator

    # Written by the coordinator.
    plan: list[Task]              # read by the agent nodes
    reply: str | None             # a refusal or clarifying question; ends the run

    # Written by the agent nodes.
    results: Annotated[dict[str, Result], merge_results]  # read by the validator

    # Written by the validator.
    feedback: list[str]           # gaps to fill on the next round; read by the coordinator
    revisions: int                # rounds so far; read by the validator and the router
    answer: str | None            # the text the user reads
    answer_rows: list[dict]       # the data behind the answer, for the dashboard later
    citations: list[Citation]     # sources for every number in the answer
