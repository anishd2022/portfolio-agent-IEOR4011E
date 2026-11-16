"""Interactive tester for the Quant agent. Run from the repo root:

    python ask_quant.py
    python ask_quant.py "What is KO's year-to-date return?"

Type a question only. Tickers come from the same resolver the coordinator uses:
S&P names (Apple → AAPL), Universe A ETFs (SPY, TLT, GLD), and Universe v2
symbols with exact case (Gold, WTI, EURUSD). Quant refuses a position that is
not on the request, so resolution matters.
"""

from __future__ import annotations

import sys
from datetime import date

import agent.quant.handle as quant
from agent.contract import Request
from agent.coordinator.resolve import resolve
from agent.quant.handle import handle

_traces = []
_run_tool_loop = quant.run_tool_loop


def _recording_loop(*args, **kwargs):
    """Keep the tool calls so they can be printed; handle() itself drops them."""
    outcome = _run_tool_loop(*args, **kwargs)
    _traces[:] = outcome.traces
    return outcome


def tickers_for(question: str) -> tuple[str, ...]:
    """Tickers named in the question, including Quant-only symbols such as SPY and Gold."""
    return tuple(symbol for _, symbol in resolve(question).pairs)


def ask(question: str, *, model=None, as_of: str | None = None) -> dict:
    """Run one Quant question and return the pieces used for local validation."""
    tickers = tickers_for(question)
    cut_off = as_of or date.today().isoformat()
    result = handle(Request(question, tickers, cut_off), model=model)
    return {
        "question": question,
        "tickers": tickers,
        "as_of": cut_off,
        "unresolved": resolve(question).unresolved,
        "text": result.text,
        "rows": [dict(row) for row in result.rows],
        "citations": list(result.citations),
        "gaps": list(result.gaps),
        "traces": list(_traces),
    }


def main(model=None):
    quant.run_tool_loop = _recording_loop
    if len(sys.argv) > 1:
        _print(ask(" ".join(sys.argv[1:]), model=model))
        return
    while True:
        question = input("\nQuestion (blank to quit): ").strip()
        if not question:
            break
        _print(ask(question, model=model))


def _print(outcome: dict) -> None:
    print("Tickers:", ", ".join(outcome["tickers"]) or "none found")
    if outcome["unresolved"]:
        print("Unresolved:", ", ".join(outcome["unresolved"]))
    print("\n" + outcome["text"])
    print()
    for index, trace in enumerate(outcome["traces"], 1):
        status = f"ERROR {trace.error}" if trace.error else "ok"
        print(f"  tool {index}: {trace.name}({trace.arguments}) -> {status}")
        if trace.error is None:
            _print_tool(trace.name, trace.value)
    if outcome["citations"] or outcome["gaps"]:
        print()
    for citation in outcome["citations"]:
        print("  cite:", citation.source, citation.ticker, citation.date, citation.id)
    for gap in outcome["gaps"]:
        print("  gap:", gap.kind, gap.name)


_ROW_KEYS = (
    "ticker",
    "other",
    "metric",
    "method",
    "display",
    "value",
    "start",
    "end",
    "n_obs",
    "found",
    "pair",
)


def _print_tool(name: str, value) -> None:
    if name == "report_gap":
        return
    records = value if isinstance(value, list) else [value]
    if not records:
        print("       (nothing returned)")
    for record in records:
        if not isinstance(record, dict):
            print("      ", record)
            continue
        shown = {key: record[key] for key in _ROW_KEYS if key in record and record[key] not in (None, "")}
        print("       row:", shown)


if __name__ == "__main__":
    main()
