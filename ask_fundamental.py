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


_SP500 = Path(__file__).resolve().parent / "data" / "sp500.csv"
_SUFFIX = {"inc", "corp", "corporation", "co", "company", "the", "class", "cl", "a", "b", "c",
           "group", "plc", "ltd", "holdings", "holding", "com", "incorporated", "and"}
_ALIASES = {"google": "GOOG", "jp morgan": "JPM", "jpmorgan": "JPM", "facebook": "META",
            "meta": "META", "berkshire": "BRK-B", "j j": "JNJ", "coke": "KO", "unitedhealthcare": "UNH",
            # Short names people use for the covered companies (from Mo's Trading-project name table)
            "costco": "COST", "cisco": "CSCO", "disney": "DIS", "jp morgan chase": "JPM",
            "pepsi": "PEP", "p g": "PG", "procter and gamble": "PG", "exxon": "XOM", "exxon mobil": "XOM",
            "unitedhealth": "UNH", "home depot": "HD", "johnson and johnson": "JNJ", "coca cola": "KO",
            "john deere": "DE", "walt disney": "DIS"}
# Names and tickers that also count in lower case ("what was nvda revenue"). Ordinary English words
# ("cat", "cost", "de", "ko", "dis", "hd", "pg", "ba", "pep", "apple") still need a capital letter.
_ANY_CASE_NAMES = {"amazon", "boeing", "caterpillar", "costco", "cisco", "deere", "disney", "alphabet", "google",
                   "jpmorgan", "coca cola", "coke", "microsoft", "nike", "nvidia", "pepsico", "pepsi", "pfizer",
                   "unitedhealth", "walmart", "exxon", "exxon mobil", "exxonmobil", "home depot",
                   "johnson and johnson", "procter and gamble"}
_ANY_CASE_TICKERS = {"AAPL", "AMZN", "CSCO", "GOOG", "GOOGL", "JNJ", "JPM", "MSFT", "NKE", "NVDA", "PFE", "UNH",
                     "WMT", "XOM"}
# Common misspellings seen in questions, mapped to the name they mean
_TYPOS = {"wallmart": "walmart", "microsft": "microsoft", "nvida": "nvidia", "amazn": "amazon", "pfzer": "pfizer",
          "exon": "exxon", "costo": "costco", "cisko": "cisco", "disny": "disney",
          "cocacola": "coca cola", "unitedhealthcare": "unitedhealth", "mircosoft": "microsoft", "aple": "apple"}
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
    for word in re.findall(r"\b[a-z]{3,5}\b", question):  # lowercase tickers that are not English words
        if word.upper() in _ANY_CASE_TICKERS and word.upper() in tickers:
            found.append(word.upper())
    text = _norm(question)
    for typo, name in _TYPOS.items():
        text = text.replace(f" {typo} ", f" {name} ")
    for name, ticker in names.items():
        if f" {name} " not in text:
            continue
        pattern = r"\b" + r"[^a-z0-9]+".join(map(re.escape, name.split())) + r"\b"
        if name in _ANY_CASE_NAMES or any(m.group(0)[0].isupper() for m in re.finditer(pattern, question, re.I)):
            found.append(ticker)  # other company names count only when capitalized
        elif any(typo for typo, fixed in _TYPOS.items() if fixed == name and re.search(rf"\b{typo}\b", question, re.I)):
            found.append(ticker)
    return tuple(dict.fromkeys(found))


def tickers_for(question: str) -> tuple[str, ...]:
    """Tickers named in the question, by symbol or by company name in data/sp500.csv."""
    symbols, names = _load_names()
    return find_tickers(question, symbols, names)


def main(model=None):
    fundamental.run_tool_loop = _recording_loop
    tickers, names = _load_names()
    while True:
        q = input("\nQuestion (blank to quit): ").strip()
        if not q:
            break
        found = find_tickers(q, tickers, names)
        print("Tickers:", ", ".join(found) or "none found")
        r = handle(Request(q, found, date.today()), model=model)
        print("\n" + r.text)

        print()
        for i, t in enumerate(_traces, 1):
            status = f"ERROR {t.error}" if t.error else "ok"
            print(f"  tool {i}: {t.name}({t.arguments}) -> {status}")
            if t.error is None:
                _print_results(t.name, t.value)

        if r.citations or r.gaps:
            print()
        for c in r.citations:
            print("  cite:", c.id, c.form, c.concept)
        for g in r.gaps:
            print("  gap:", g.kind, g.name)


_ROW_KEYS = ("ticker", "concept", "ratio", "form", "value", "period_end", "period_of_report", "found")


def _print_results(name, value):
    """Print what one tool call returned, under that call."""
    if name == "report_gap":
        return  # listed with the gaps at the bottom
    records = value if isinstance(value, list) else [value]
    if not records:
        print("       (nothing returned)")
    for rec in records:
        if not isinstance(rec, dict):
            print("      ", rec)
        elif name in ("search_filings", "get_filing_section"):
            text = (rec.get("text") or "")[:120].replace("\n", " ")
            print("       passage:", rec.get("ticker"), rec.get("item"), rec.get("filing_date"), "|", text)
        else:
            print("       row:", {k: rec[k] for k in _ROW_KEYS if k in rec})

if __name__ == "__main__":
    main()
