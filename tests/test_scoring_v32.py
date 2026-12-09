"""Score 1 (deterministic factual correctness), grading rules v3.2: which answer formats pass and why.

Every case is a regression test: (answer, passes?, reason). The expected value is fixed so the table reads like the
methodology document (evals/findings/grading_methodology.md, "Edge cases"). No API calls.
"""

from __future__ import annotations

import pytest

from evals.dataset import Item
from evals.graders import grade


def _item(value: float, unit: str, oracle: str, args: dict, detail: dict, metric: str | None = None,
          question: str = "What was Coca-Cola's net income last fiscal year?", tol: dict | None = None) -> Item:
    expected = {"name": "x", "oracle": oracle, "args": args, "unit": unit, "required": True, "value": value,
                "oracle_detail": {"value": value, **detail}, **(tol or {"tolerance_rel": 0.005})}
    if metric:
        expected["metric"] = metric
    spec = {"disposition": "answer", "category": "single_fact", "complexity": "simple_fact", "grading": "code",
            "match_all": False, "requires_citation": True, "expected_values": [expected]}
    return Item("x", "x", question, "2026-11-10", [args.get("ticker", "")], spec, [expected])


KO_NI = _item(560e6, "usd", "annual_line", {"ticker": "KO", "concept": "net_income"}, {"fiscal_year": 2025},
              metric="net_income")
KO_MARGIN = _item(0.2435, "fraction", "ratio", {"ticker": "KO", "ratio": "net_margin"}, {"fiscal_year": 2025},
                  metric="net_margin", question="What was Coca-Cola's net margin last fiscal year?")
KO_EPS = _item(2.47, "usd_per_share", "annual_line", {"ticker": "KO", "concept": "eps_diluted"}, {"fiscal_year": 2025},
               metric="eps", question="What was Coca-Cola's diluted EPS last fiscal year?")
BA_RET = _item(-0.1183, "fraction", "stat", {"ticker": "BA", "metric": "total_return", "years": 3},
               {"date": "2026-11-10"}, metric="total_return", question="What was Boeing's 3-year total return?")
UNRATE = _item(-0.2, "percent_points", "macro_change", {"series": "UNRATE", "years": 1},
               {"date": "2026-09-01", "prior_date": "2025-09-01"}, metric="unemployment",
               question="How did unemployment change over the past year?", tol={"tolerance_abs": 0.02})
PE = _item(54.24, "multiple", "price_multiple", {"ticker": "KO", "value": 2.47}, {}, metric="pe",
           question="What is Coca-Cola's P/E?")

CASES = [
    # ---- equivalent formats of $560 million: pass
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560M.", True, "M suffix with $"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560 million.", True, "scale word with $"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560,000,000.", True, "full digits with $"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was 560 million dollars.", True, "scale word + dollars"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was USD 560 million.", True, "USD prefix"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $0.56 billion.", True, "other scale, same value"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was 560 (in millions of USD).", True, "unit declared in the sentence"),
    (KO_NI, "Coca-Cola (fiscal 2025, $ in millions): net income 560.", True, "unit declared for the sentence"),
    (KO_NI, "| Coca-Cola, fiscal 2025 | $ millions |\n|---|---|\n| Net income | 560 |", True, "unit in the table header"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $300M + $260M = $560M.", True, "shown arithmetic: operands are inputs"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560M ($300M from beverages plus $260M from bottling).", True,
     "components of the total are not contradictions"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560M, up from $500M in fiscal 2024.", True, "a prior-year comparison"),
    (KO_NI, "Coca-Cola's latest annual net income was $560M.", True, "'latest annual' states the period"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $559.8M.", True, "within the 0.5% tolerance"),
    # ---- ambiguous or wrong: fail
    (KO_NI, "Coca-Cola's fiscal 2025 net income was 560.", False, "no unit: 560 dollars or 560 million?"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560.", False, "$560 is 560 dollars"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $0.6 billion.", False, "one significant figure, 7% off"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $575M.", False, "2.7% off, beyond tolerance"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560 billion.", False, "wrong scale"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was -$560M.", False, "wrong sign"),
    (KO_NI, "Coca-Cola reported a net loss of $560M for fiscal 2025.", False, "a profit stated as a loss"),
    (KO_NI, "PepsiCo's fiscal 2025 net income was $560M.", False, "wrong company"),
    (KO_NI, "Coca-Cola's fiscal 2024 net income was $560M.", False, "wrong period"),
    (KO_NI, "Coca-Cola's fiscal 2025 revenue was $560M.", False, "wrong metric"),
    (KO_NI, "Coca-Cola's net income was $560M.", False, "no period stated anywhere"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560M. Some sources say $610M.", False,
     "a contradicting value for the same company, metric and period"),
    (KO_NI, "Coca-Cola's fiscal 2025 net income was $560M; its fiscal 2025 net income was also reported as $610M.",
     False, "contradiction no longer hidden by the word 'net'"),
    # ---- percentages and decimals
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 24.4%.", True, "percent"),
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 24.35 percent.", True, "percent word"),
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 0.2435.", True, "bare decimal ratio"),
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 24%.", True, "two significant figures, within rounding"),
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 0.24%.", False, "a percent of a percent"),
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 24.", False, "whole number with no unit"),
    (KO_MARGIN, "Coca-Cola's fiscal 2025 net margin was 24.4 pp.", False, "a margin is not in percentage points"),
    # ---- per-share and multiples
    (KO_EPS, "Coca-Cola's fiscal 2025 diluted EPS was $2.47.", True, "dollars"),
    (KO_EPS, "Coca-Cola's fiscal 2025 diluted EPS was 2.47.", True, "bare number labelled EPS: no scale ambiguity"),
    (KO_EPS, "Coca-Cola's fiscal 2025 diluted EPS was $2.47 million.", False, "a scaled amount is not per share"),
    (PE, "Coca-Cola's P/E is 54.2x.", True, "multiple with x"),
    (PE, "Coca-Cola's P/E is about 54.", True, "two significant figures"),
    (PE, "Coca-Cola's P/E = $133.97 / $2.47 = 54.2.", True, "operands of shown arithmetic"),
    (PE, "Coca-Cola's P/E is 54.2%.", False, "a multiple is not a percent"),
    # ---- signs, tickers, windows
    (BA_RET, "BA fell 11.8% over the past 3 years.", True, "upper-case ticker names the company; 'fell' is the sign"),
    (BA_RET, "Boeing's 3-year total return was -0.118.", True, "bare signed decimal"),
    (BA_RET, "Boeing returned 11.8% over the past 3 years.", False, "missing minus sign"),
    (BA_RET, "Boeing rose 11.8% over the past 3 years.", False, "wrong direction"),
    (BA_RET, "Boeing returned -11.8% over the past 5 years.", False, "different window"),
    # ---- rate changes
    (UNRATE, "Unemployment fell 0.2 percentage points from September 2025 to September 2026.", True, "pp"),
    (UNRATE, "Unemployment fell 20 bps from September 2025 to September 2026.", True, "basis points"),
    (UNRATE, "Unemployment fell 0.2% from September 2025 to September 2026.", False,
     "a rate change in % reads as a relative change (0.2% of 4.1%)"),
    (UNRATE, "Unemployment rose 0.2 percentage points from September 2025 to September 2026.", False, "wrong direction"),
]


@pytest.mark.parametrize("item,answer,passes,why", CASES, ids=[c[3] for c in CASES])
def test_score1_formats(item, answer, passes, why):
    g = grade(item, {"status": "ok", "answer": answer, "system": "single_agent", "tools": [], "detail": {}})
    assert g["factual_success"] is passes, (why, g["checks"].get("values"), g["checks"].get("contradicted"))
