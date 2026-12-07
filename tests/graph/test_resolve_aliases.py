"""Plain asset words resolve to tickers, and risk terms are never mistaken for company names."""

import pandas as pd
import pytest
import yaml

from agent.coordinator.resolve import _ALIASES_CSV, asset_aliases, quant_symbols, resolve
from agent.coordinator.route import _user_message

QUERIES = _ALIASES_CSV.parent.parent / "tests" / "queries.yaml"


def _symbols(question):
    return [symbol for _, symbol in resolve(question).pairs]


def test_every_alias_names_a_symbol_quant_can_price_or_is_marked_not_covered():
    frame = pd.read_csv(_ALIASES_CSV, comment="#", dtype=str, keep_default_na=False)
    known = quant_symbols()
    bad = [(p, s) for p, s in zip(frame["phrase"], frame["symbol"]) if s and s not in known]
    assert bad == []
    assert frame["phrase"].str.lower().is_unique
    assert all(note for symbol, note in zip(frame["symbol"], frame["note"]) if not symbol)


@pytest.mark.parametrize(
    "question, expected",
    [
        ("How did oil do over the last year?", ["USO"]),
        ("How did gold do vs the S&P 500 in 2022?", ["GLD", "SPY"]),
        ("How did gold futures do this year?", ["Gold"]),
        ("What is the price of Gold?", ["Gold"]),  # a typed Universe v2 symbol is the future
        ("Brent crude vs WTI crude over 5 years", ["BNO", "WTI"]),
        ("How did heating oil and natural gas move?", ["HeatOil", "UNG"]),  # not USO
        ("Correlation of the euro, yen and the dollar index", ["FXE", "FXY", "DXY"]),
        ("How did the Russell 2000 do against emerging markets?", ["IWM", "EEM"]),
        ("How did long-term treasuries and junk bonds do in 2022?", ["TLT", "HYG"]),
        ("What is the Euro Stoxx 50 and Hang Seng correlation?", ["FEZ", "HSI"]),
        ("How did tech stocks do?", ["XLK"]),
    ],
)
def test_plain_asset_words_resolve(question, expected):
    assert _symbols(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Show me Apple's financials",          # not XLF
        "What was Apple's operating cash flow?",  # not BIL
        "What are Coca-Cola's biggest risks?",
    ],
)
def test_filing_questions_pick_up_no_asset_alias(question):
    assert all(symbol in {"AAPL", "KO"} for symbol in _symbols(question))


@pytest.mark.parametrize(
    "question",
    [
        "What is the VaR of my 60/40 SPY/TLT portfolio?",
        "What is the CVaR and Monte Carlo VaR of 70/30 QQQ/IEF?",
        "Compare Gold and GLD",
        "What is the 95% VaR in January for my SPY position?",
        "What is the CPI and GDP trend?",
        "What was Bank of America revenue?",
    ],
)
def test_risk_terms_and_question_words_are_never_unresolved(question):
    assert resolve(question).unresolved == ()


def test_a_dotted_company_name_is_still_unresolved():
    assert "J.P. Morgan" in resolve("What was J.P. Morgan's revenue?").unresolved


def test_crypto_is_reported_as_not_covered_and_reaches_the_coordinator():
    found = resolve("Is bitcoin correlated with tech stocks?")
    assert found.unsupported == ("bitcoin",)
    assert _symbols("Is bitcoin correlated with tech stocks?") == ["XLK"]
    message = _user_message("Is bitcoin correlated with tech stocks?", "2026-11-10", found, (), (), (), {})
    assert "Not covered: bitcoin" in message
    assert "Unresolved: none" in message


def test_the_longest_alias_wins_and_each_word_is_read_once():
    phrases = [phrase for phrase, _, _ in asset_aliases()]
    assert phrases.index("heating oil") < phrases.index("oil")
    assert phrases.index("brent crude futures") < phrases.index("brent crude") < phrases.index("crude")


def test_quant_evaluation_questions_resolve_to_their_tickers():
    rows = [row for row in yaml.safe_load(QUERIES.read_text()) if row.get("quant_run")]
    for row in rows:
        got = set(_symbols(row["question"]))
        if not got:  # e.g. "Is my portfolio risky?" names no holdings: the user must give them
            continue
        assert got == set(row["tickers"]), row["id"]


def test_short_company_names_and_lowercase_tickers_resolve():
    from agent.coordinator.resolve import resolve
    cases = {"What was Disney's net income?": "DIS", "Cisco: operating margin?": "CSCO",
             "What did Exxon Mobil earn in diluted EPS?": "XOM", "Costco: Sharpe ratio over five years?": "COST",
             "what was nvda revenue last year": "NVDA", "what was Wallmart revenue last year": "WMT",
             "what was P&G revenue last year": "PG", "Pepsi's net margin?": "PEP"}
    for question, ticker in cases.items():
        assert ticker in resolve(question).symbols, question


def test_lowercase_english_words_still_need_a_capital():
    from agent.coordinator.resolve import resolve
    for question in ("what was cat revenue last year", "what did it cost last year", "is apple pie a stock"):
        assert not resolve(question).symbols, question
