"""Interactive tester for the fundamentals agent. Run from the repo root:
    python ask_fundamental.py

Type a question only. The tickers are found in the question the way the
coordinator will hand them over: by S&P 500 ticker symbol (e.g. AAPL) or
company name (e.g. Apple, Coca-Cola, JPMorgan) from data/sp500.csv.
"""
import re
from datetime import date
from pathlib import Path

import pandas as pd

import agent.fundamental.handle as fundamental
from agent.contract import Request
from agent.fundamental.handle import handle

_traces = []
_run_tool_loop = fundamental.run_tool_loop


def _recording_loop(*args, **kwargs):
    """Keep the tool calls so they can be printed; handle() itself drops them."""
    outcome = _run_tool_loop(*args, **kwargs)
    _traces[:] = outcome.traces
    return outcome


fundamental.run_tool_loop = _recording_loop

_SP500 = Path(__file__).resolve().parent / "data" / "sp500.csv"
_SUFFIX = {"inc", "corp", "corporation", "co", "company", "the", "class", "cl", "a", "b", "c",
           "group", "plc", "ltd", "holdings", "holding", "com", "incorporated", "and"}
_ALIASES = {"google": "GOOG", "jp morgan": "JPM", "jpmorgan": "JPM", "facebook": "META",
            "meta": "META", "berkshire": "BRK-B", "j j": "JNJ", "coke": "KO", "unitedhealthcare": "UNH"}
_NOT_TICKERS = {"IT", "ON", "ALL", "NOW", "ARE", "SO", "KEY", "LOW", "PM", "MA", "DE", "EG", "CEO", "EPS"}


def _norm(text: str) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split()) + " "


def _load_names() -> tuple[set[str], dict[str, str]]:
    frame = pd.read_csv(_SP500, comment="#", dtype=str).drop_duplicates("cik")
    names = {}
    for ticker, name in zip(frame["ticker"], frame["name"]):
        words = _norm(name.replace("+", " ")).split()
        while words and words[-1] in _SUFFIX:
            words.pop()
        if words:
            names.setdefault(" ".join(words), ticker)
    names.update(_ALIASES)
    return set(pd.read_csv(_SP500, comment="#", dtype=str)["ticker"]), names


def find_tickers(question: str, tickers: set[str], names: dict[str, str]) -> tuple[str, ...]:
    found = []
    for word in re.findall(r"\b[A-Z][A-Z.\-]{1,5}\b", question):
        word = word.replace(".", "-")
        if word in tickers and word not in _NOT_TICKERS:
            found.append(word)
    text = _norm(question)
    for name, ticker in names.items():
        if f" {name} " not in text:
            continue
        pattern = r"\b" + r"[^a-z0-9]+".join(map(re.escape, name.split())) + r"\b"
        if any(m.group(0)[0].isupper() for m in re.finditer(pattern, question, re.I)):
            found.append(ticker)  # company names count only when capitalized
    return tuple(dict.fromkeys(found))


def main(model=None):
    tickers, names = _load_names()
    while True:
        q = input("\nQuestion (blank to quit): ").strip()
        if not q:
            break
        found = find_tickers(q, tickers, names)
        print("Tickers:", ", ".join(found) or "none found")
        r = handle(Request(q, found, date.today()), model=model)
        for i, t in enumerate(_traces, 1):
            status = f"ERROR {t.error}" if t.error else "ok"
            print(f"  tool {i}: {t.name}({t.arguments}) -> {status}")
        print("\n" + r.text)
        for row in r.rows:
            print("  row:", {k: row[k] for k in ("kind", "ticker", "concept", "ratio", "value", "period_end", "found") if k in row})
        for p in r.passages:
            print("  passage:", p.get("ticker"), p.get("item"), p.get("filing_date"), "|", (p.get("text") or "")[:120].replace("\n", " "))
        for c in r.citations:
            print("  cite:", c.id, c.form, c.concept)
        for g in r.gaps:
            print("  gap:", g.kind, g.name)


if __name__ == "__main__":
    main()
