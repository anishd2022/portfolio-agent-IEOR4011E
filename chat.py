"""Back-and-forth chat with the full LangGraph pipeline (coordinator + agents + validator).

Run from the repo root:

    python chat.py

The session keeps `history`, so when the coordinator asks for portfolio size, risk
tolerance, or a date, your next message continues that thread. Blank line quits.
"""

from __future__ import annotations

from agent.graph.graph import build_graph


def main() -> None:
    graph = build_graph()
    history: list[dict] = []
    print("Finance agent chat. Same thread until you quit (blank line).")
    print("Example follow-up after a clarifying ask:")
    print('  $50k, moderate risk, 5-year horizon, prefer stock not options, as of today')
    while True:
        try:
            question = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            break
        state = graph.invoke(
            {
                "question": question,
                "history": history,
                "revisions": 0,
                "feedback": [],
            }
        )
        history = state.get("history") or history
        reply = (state.get("answer") or state.get("reply") or "").strip()
        print("\nAgent:")
        print(reply or "(no answer)")
        validation = state.get("validation") or {}
        if validation.get("verdict"):
            print(f"\n[validation: {validation['verdict']}]")


if __name__ == "__main__":
    main()
