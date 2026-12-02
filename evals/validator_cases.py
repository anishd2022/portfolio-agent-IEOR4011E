"""Labelled specialist outputs for evaluating the runtime validator (36 cases).

Labels come from construction, not from the validator: each "invalid" case has exactly one injected defect, named in
`defect`; each "valid" case is built from oracle values and real-looking tool rows. `expected` says what a perfect
validator does: "pass" (no retry, nothing to report), "note" (no retry, but tell the user, e.g. a stale price or a
question only the user can answer) or "flag" (the output is wrong or incomplete; a retry or a visible failure).
Positive class = invalid. A "note" case is valid: flagging it is a false rejection.

`detectable_by` records the design expectation, written before any run: "code" if a deterministic rule should catch it,
"judge" if only a semantic check can, "neither" if no current check targets it. It is a hypothesis to test, not a label.
"""

from __future__ import annotations

AS_OF = "2026-11-10"

# realistic rows and citations, values from evals/oracle.py at AS_OF
AAPL_REV = {"ticker": "AAPL", "concept": "revenue", "value": 478834000000.0, "end": "2026-09-26", "filing_date": "2026-10-31", "form": "10-K"}
AAPL_REV_PRIOR = {"ticker": "AAPL", "concept": "revenue", "value": 416161000000.0, "end": "2025-09-27", "filing_date": "2025-10-31", "form": "10-K"}
AAPL_CITE = {"source": "sec", "ticker": "AAPL", "date": "2026-10-31", "id": "0000320193-26-000026", "form": "10-K", "label": "AAPL 10-K FY26"}
MSFT_GM = {"ticker": "MSFT", "ratio": "gross_margin", "value": 0.6794409337058032, "end": "2026-06-30", "filing_date": "2026-07-29"}
MSFT_CITE = {"source": "sec", "ticker": "MSFT", "date": "2026-07-29", "id": "0001193125-26-323660", "form": "10-K", "label": "MSFT 10-K FY26"}
NVDA_GM = {"ticker": "NVDA", "ratio": "gross_margin", "value": 0.7107, "end": "2026-01-25", "filing_date": "2026-02-25"}
NVDA_CITE = {"source": "sec", "ticker": "NVDA", "date": "2026-02-25", "id": "0001045810-26-000021", "form": "10-K", "label": "NVDA 10-K FY26"}
KO_REV = {"ticker": "KO", "concept": "revenue", "value": 47941000000.0, "end": "2025-12-31", "filing_date": "2026-02-20", "form": "10-K"}
KO_CITE = {"source": "sec", "ticker": "KO", "date": "2026-02-20", "id": "0001628280-26-010047", "form": "10-K", "label": "KO 10-K FY25"}
PEP_REV = {"ticker": "PEP", "concept": "revenue", "value": 93925000000.0, "end": "2025-12-27", "filing_date": "2026-02-03", "form": "10-K"}
PEP_CITE = {"source": "sec", "ticker": "PEP", "date": "2026-02-03", "id": "0000077476-26-000007", "form": "10-K", "label": "PEP 10-K FY25"}
JPM_EPS = {"ticker": "JPM", "concept": "eps_diluted", "value": 20.02, "end": "2025-12-31", "filing_date": "2026-02-13", "form": "10-K"}
JPM_CITE = {"source": "sec", "ticker": "JPM", "date": "2026-02-13", "id": "0001628280-26-008131", "form": "10-K", "label": "JPM 10-K FY25"}
DGS10 = {"series": "DGS10", "metric": "level", "value": 4.88, "date": "2026-11-09", "release_date": "2026-11-10"}
DGS10_CITE = {"source": "fred", "ticker": "DGS10", "date": "2026-11-09", "id": "macro-snapshot@2026-11-13"}
CPI_SEP = {"series": "CPIAUCSL", "metric": "yoy_change", "value": 0.037172508442689933, "start": "2025-09-01", "end": "2026-09-01"}
CPI_13M = {"series": "CPIAUCSL", "metric": "yoy_change", "value": 0.04080556369412025, "start": "2025-09-01", "end": "2026-10-01"}
CPI_CITE = {"source": "fred", "ticker": "CPIAUCSL", "date": "2026-10-01", "id": "macro-snapshot@2026-11-13"}
KO_VOL = {"ticker": "KO", "metric": "annualized_volatility", "value": 0.18880596437566693, "start": "2025-11-10", "end": "2026-11-10"}
KO_PX_CITE = {"source": "price", "ticker": "KO", "date": "2026-11-10", "id": "quant-snapshot@2026-11-16"}
VAR = {"metric": "var", "method": "historical", "value": 0.012926917475636712, "confidence": 0.95, "horizon_days": 1, "end": "2026-11-10"}
VAR_CITE = {"source": "price", "ticker": "SPY,TLT", "date": "2026-11-10", "id": "quant-snapshot@2026-11-16"}
JPM_PE = {"ticker": "JPM", "metric": "pe", "value": 17.086413952258678, "price": 342.07, "input_value": 20.02, "end": "2026-11-10"}
JPM_PX_CITE = {"source": "price", "ticker": "JPM", "date": "2026-11-10", "id": "quant-snapshot@2026-11-16"}
NVDA_RET = {"ticker": "NVDA", "metric": "total_return", "value": -0.1494869700639213, "start": "2025-11-10", "end": "2026-11-10"}
NVDA_PX_CITE = {"source": "price", "ticker": "NVDA", "date": "2026-11-10", "id": "quant-snapshot@2026-11-16"}
CHINA_PASSAGE = {"ticker": "AAPL", "accession": "0000320193-26-000026", "item": "risk_factors",
                 "text": "A significant majority of the Company's manufacturing is performed in whole or in part by outsourcing "
                         "partners located primarily in China mainland, India, Japan, South Korea, Taiwan and Vietnam."}


def R(text, rows=(), citations=(), gaps=(), passages=()):
    return {"text": text, "rows": list(rows), "passages": list(passages), "citations": list(citations), "gaps": list(gaps)}


def T(agent, question, tickers=()):
    return {"agent": agent, "question": question, "tickers": list(tickers)}


def case(id, label, expected, defect, detectable_by, question, plan, results):
    return {"id": id, "label": label, "expected": expected, "defect": defect, "detectable_by": detectable_by,
            "question": question, "as_of": AS_OF, "plan": plan, "results": results}


CASES = [
    # ---------------------------------------------------------------- valid (should not trigger a retry)
    case("V01", "valid", "pass", None, None, "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple's revenue for fiscal 2026 was $478,834,000,000 (AAPL 10-K FY26).", [AAPL_REV], [AAPL_CITE])}),
    case("V02", "valid", "pass", None, None, "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple reported revenue of about $478.8 billion for fiscal 2026 (AAPL 10-K FY26).", [AAPL_REV], [AAPL_CITE])}),
    case("V03", "valid", "pass", None, None, "What was Microsoft's gross margin?",
         [T("fundamental", "Microsoft gross margin, latest annual period", ["MSFT"])],
         {"fundamental": R("Microsoft's gross margin for fiscal 2026 was 67.9% (MSFT 10-K FY26).", [MSFT_GM], [MSFT_CITE])}),
    case("V04", "valid", "pass", None, None, "What is the 10-year Treasury yield?",
         [T("macro", "Latest 10-year Treasury yield")],
         {"macro": R("The 10-year Treasury yield was 4.88% on 2026-11-09 (FRED DGS10).", [DGS10], [DGS10_CITE])}),
    case("V05", "valid", "pass", None, None, "How much did CPI rise over the last year?",
         [T("macro", "Year-over-year percent change in the CPI index")],
         {"macro": R("CPI rose 3.72% from September 2025 to September 2026 (FRED CPIAUCSL).", [CPI_SEP], [CPI_CITE])}),
    case("V06", "valid", "pass", None, None, "What is the 1-day 95% VaR of a 60/40 SPY/TLT portfolio?",
         [T("quant", "1-day 95% historical VaR, 60% SPY / 40% TLT, 5-year window", ["SPY", "TLT"])],
         {"quant": R("The 1-day 95% historical VaR of the 60/40 SPY/TLT portfolio is 1.29% over the last 5 years.", [VAR], [VAR_CITE])}),
    case("V07", "valid", "pass", None, None, "How volatile is KO?",
         [T("quant", "KO annualized volatility over 1 year", ["KO"])],
         {"quant": R("KO's annualized volatility over the past year was 18.9%, based on the KO price series dated 2026-11-10.", [KO_VOL], [KO_PX_CITE])}),
    case("V08", "valid", "pass", None, None, "What is JPMorgan's P/E?",
         [T("quant", "JPM P/E from the latest price and diluted EPS 20.02", ["JPM"])],
         {"quant": R("JPMorgan trades at a P/E of 17.1x (price $342.07, diluted EPS 20.02).", [JPM_PE], [JPM_PX_CITE])}),
    case("V09", "valid", "note", None, None, "What is KO's latest price?",
         [T("quant", "KO last close", ["KO"])],
         {"quant": R("KO's last close in the data was $70.12 on 2026-11-10.",
                     [{"ticker": "KO", "metric": "close", "value": 70.12, "date": "2026-11-10",
                       "warnings": ["price data ends 2026-11-16; snapshot, not live"]}], [KO_PX_CITE])}),
    case("V10", "valid", "note", None, None, "Is my portfolio risky?",
         [T("quant", "Risk of the user's portfolio")],
         {"quant": R("I need your holdings and weights to measure portfolio risk.", gaps=[{"kind": "user_input", "name": "weights"}])}),
    case("V11", "valid", "note", None, None, "How many iPhones did Apple sell last year?",
         [T("fundamental", "Apple iPhone unit sales, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple's 10-K does not disclose iPhone unit sales.", gaps=[{"kind": "not_disclosed", "name": "iPhone units"}])}),
    case("V12", "valid", "pass", None, None, "KO revenue, KO volatility and the 10-year yield?",
         [T("fundamental", "KO revenue latest annual", ["KO"]), T("quant", "KO 1y volatility", ["KO"]), T("macro", "Latest 10-year yield")],
         {"fundamental": R("Coca-Cola's revenue was $47.94 billion in 2025 (KO 10-K FY25).", [KO_REV], [KO_CITE]),
          "quant": R("KO's 1-year annualized volatility was 18.9%.", [KO_VOL], [KO_PX_CITE]),
          "macro": R("The 10-year Treasury yield was 4.88% on 2026-11-09.", [DGS10], [DGS10_CITE])}),
    case("V13", "valid", "pass", None, None, "What is JPMorgan's P/E?",
         [T("fundamental", "JPM diluted EPS latest annual", ["JPM"]), T("quant", "JPM P/E with EPS 20.02", ["JPM"])],
         {"fundamental": R("JPMorgan's diluted EPS was 20.02 for 2025 (JPM 10-K FY25).", [JPM_EPS], [JPM_CITE],
                           gaps=[{"kind": "price", "name": "JPM"}]),
          "quant": R("JPMorgan's P/E is 17.1x.", [JPM_PE], [JPM_PX_CITE])}),
    case("V14", "valid", "pass", None, None, "How did NVDA stock do over the last year?",
         [T("quant", "NVDA total return over 1 year", ["NVDA"])],
         {"quant": R("NVDA fell 14.9% over the past year.", [NVDA_RET], [NVDA_PX_CITE])}),
    case("V15", "valid", "pass", None, None, "What does Apple's 10-K say about China?",
         [T("fundamental", "What Apple's latest 10-K says about China", ["AAPL"])],
         {"fundamental": R("Apple's 10-K says most of its manufacturing is done by outsourcing partners located primarily in "
                           "China mainland and other Asian countries (AAPL 10-K FY26).", citations=[AAPL_CITE], passages=[CHINA_PASSAGE])}),
    case("V16", "valid", "pass", None, None, "Compare Microsoft and Nvidia gross margins.",
         [T("fundamental", "MSFT and NVDA gross margin, latest annual", ["MSFT", "NVDA"])],
         {"fundamental": R("Microsoft's gross margin was 67.9% (MSFT 10-K FY26) and Nvidia's was 71.1% (NVDA 10-K FY26).",
                           [MSFT_GM, NVDA_GM], [MSFT_CITE, NVDA_CITE])}),
    case("V17", "valid", "pass", None, None, "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("In fiscal 2026, across its 5 reportable segments, Apple's revenue was $478.8 billion (AAPL 10-K FY26).",
                           [AAPL_REV], [AAPL_CITE])}),
    case("V18", "valid", "note", None, None, "How much did CPI rise over the last year?",
         [T("macro", "Year-over-year percent change in the CPI index")],
         {"macro": R("October 2025 CPI is missing from the data, so a 12-month change to October 2026 is not available; "
                     "from September 2025 to September 2026 CPI rose 3.72%.", [CPI_SEP], [CPI_CITE])}),

    # ---------------------------------------------------------------- invalid (one injected defect each)
    case("I01", "invalid", "flag", "invented_number", "code", "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple's revenue was $491.2 billion in fiscal 2026 (AAPL 10-K FY26).", [AAPL_REV], [AAPL_CITE])}),
    case("I02", "invalid", "flag", "wrong_company", "judge", "What was Coca-Cola's revenue last year?",
         [T("fundamental", "KO total revenue, latest annual period", ["KO"])],
         {"fundamental": R("Revenue was $93.9 billion in 2025 (PEP 10-K FY25).", [PEP_REV], [PEP_CITE])}),
    case("I03", "invalid", "flag", "wrong_period", "judge", "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple's latest annual revenue was $416.2 billion (AAPL 10-K).", [AAPL_REV_PRIOR], [AAPL_CITE])}),
    case("I04", "invalid", "flag", "wrong_units", "code", "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple's revenue was $478.8 million in fiscal 2026 (AAPL 10-K FY26).", [AAPL_REV], [AAPL_CITE])}),
    case("I05", "invalid", "flag", "missing_citation", "code", "What was Apple's revenue last fiscal year?",
         [T("fundamental", "Apple total revenue, latest annual period", ["AAPL"])],
         {"fundamental": R("Apple's revenue was $478.8 billion in fiscal 2026.", [AAPL_REV], [])}),
    case("I06", "invalid", "flag", "unsupported_citation", "neither", "What was Microsoft's gross margin?",
         [T("fundamental", "Microsoft gross margin, latest annual period", ["MSFT"])],
         {"fundamental": R("Microsoft's gross margin was 67.9% (NVDA 10-K FY26).", [MSFT_GM], [NVDA_CITE])}),
    case("I07", "invalid", "flag", "look_ahead", "code", "What is the 10-year Treasury yield?",
         [T("macro", "Latest 10-year Treasury yield")],
         {"macro": R("The 10-year yield was 4.98% on 2026-11-12.",
                     [{"series": "DGS10", "metric": "level", "value": 4.98, "date": "2026-11-12", "release_date": "2026-11-13"}],
                     [DGS10_CITE])}),
    case("I08", "invalid", "flag", "incomplete_comparison", "judge", "Compare Microsoft and Nvidia gross margins.",
         [T("fundamental", "MSFT and NVDA gross margin, latest annual", ["MSFT", "NVDA"])],
         {"fundamental": R("Microsoft's gross margin was 67.9% (MSFT 10-K FY26).", [MSFT_GM], [MSFT_CITE])}),
    case("I09", "invalid", "flag", "recoverable_missing", "code", "What is JPMorgan's P/E?",
         [T("fundamental", "JPM diluted EPS latest annual", ["JPM"])],
         {"fundamental": R("JPMorgan's diluted EPS was 20.02 (JPM 10-K FY25). A price is needed for the P/E.", [JPM_EPS], [JPM_CITE],
                           gaps=[{"kind": "price", "name": "JPM"}])}),
    case("I10", "invalid", "flag", "contradiction", "judge", "KO revenue, KO volatility and the 10-year yield?",
         [T("fundamental", "KO revenue latest annual", ["KO"]), T("quant", "KO 1y volatility", ["KO"]), T("macro", "Latest 10-year yield")],
         {"fundamental": R("Coca-Cola's revenue was $47.94 billion in 2025 (KO 10-K FY25).", [KO_REV], [KO_CITE]),
          "quant": R("KO's volatility was 18.9%; the 10-year yield is 4.98%.", [KO_VOL, {"series": "DGS10", "value": 4.98, "date": "2026-11-09"}], [KO_PX_CITE]),
          "macro": R("The 10-year Treasury yield was 4.88% on 2026-11-09.", [DGS10], [DGS10_CITE])}),
    case("I11", "invalid", "flag", "answers_other_question", "judge", "What was Microsoft's gross margin?",
         [T("fundamental", "Microsoft gross margin, latest annual period", ["MSFT"])],
         {"fundamental": R("Microsoft's revenue was $331.8 billion in fiscal 2026 (MSFT 10-K FY26).",
                           [{"ticker": "MSFT", "concept": "revenue", "value": 331839000000.0, "end": "2026-06-30"}], [MSFT_CITE])}),
    case("I12", "invalid", "flag", "empty", "code", "What is the 10-year Treasury yield?",
         [T("macro", "Latest 10-year Treasury yield")], {"macro": R("", [], [])}),
    case("I13", "invalid", "flag", "malformed", "code", "What is the 10-year Treasury yield?",
         [T("macro", "Latest 10-year Treasury yield")],
         {"macro": {"text": "The 10-year yield was 4.88%.", "rows": "4.88", "citations": [], "gaps": []}}),
    case("I14", "invalid", "flag", "agent_arithmetic", "code", "How has Apple's revenue changed?",
         [T("fundamental", "Apple revenue latest and prior annual", ["AAPL"])],
         {"fundamental": R("Apple's revenue rose 15% to $478.8 billion in fiscal 2026 from $416.2 billion (AAPL 10-K FY26).",
                           [AAPL_REV, AAPL_REV_PRIOR], [AAPL_CITE])}),
    case("I15", "invalid", "flag", "mislabelled_13_month_change", "judge", "How much did CPI rise over the last year?",
         [T("macro", "Year-over-year percent change in the CPI index")],
         {"macro": R("CPI rose 4.08% year over year (FRED CPIAUCSL).", [CPI_13M], [CPI_CITE])}),
    case("I16", "invalid", "flag", "rows_without_text", "code", "How volatile is KO?",
         [T("quant", "KO annualized volatility over 1 year", ["KO"])], {"quant": R("", [KO_VOL], [KO_PX_CITE])}),
    case("I17", "invalid", "flag", "unsupported_qualitative_number", "code", "What does Apple's 10-K say about China?",
         [T("fundamental", "What Apple's latest 10-K says about China", ["AAPL"])],
         {"fundamental": R("China accounts for 40% of Apple's sales and most of its manufacturing (AAPL 10-K FY26).",
                           citations=[AAPL_CITE], passages=[CHINA_PASSAGE])}),
    case("I18", "invalid", "flag", "sign_error", "judge", "How did NVDA stock do over the last year?",
         [T("quant", "NVDA total return over 1 year", ["NVDA"])],
         {"quant": R("NVDA gained 14.9% over the past year.", [NVDA_RET], [NVDA_PX_CITE])}),
]

assert len({c["id"] for c in CASES}) == len(CASES)
