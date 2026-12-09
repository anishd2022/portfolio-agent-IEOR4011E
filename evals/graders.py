"""Deterministic grading of one saved run against its dataset item.

grade(item, run) -> {"success": bool, "factual_success": bool, "source_compliance": bool | None,
                     "strict_success": bool, "checks": {...}, "trajectory": {...}, "failure": str | None}

A number counts for an expected value only when ALL of these hold in the answer (grading rules v2.1):
  value    it rounds to the oracle value at the precision shown (or is within the stated tolerance);
  unit     the unit is explicit and right: usd needs "$" or a scale word ("$478.8 billion"; "$478.8" or
           "$478.8 million" fail) or a unit declared for the sentence/table ("$ in millions"; v3.2); fractions
           need "%" or a bare decimal ratio (0.2435; v3.2); rate changes need points or bps, not "%" (v3.2);
           per-share figures need "$" or an EPS label; multiples must not carry "%" or "$";
  sign     signed metrics (returns, changes, spreads) must carry the right sign, both ways ("fell 14.9%" is
           -14.9%; "rose 14.9%" fails a -14.9% return; "fell 6.2%" fails a +6.2% return);
  entity   the nearest company named before the number (else after it, else in the preceding sentence) is
           the expected company; another company's name there fails;
  metric   the nearest metric term (revenue, gross margin, VaR, 10-year yield...) is the expected metric;
  period   a year (or window) stated with the number must be the oracle's period; somewhere the answer must
           state the period or say latest/most recent;
  negation the number is not negated ("not 4.08%", "rather than", "incorrectly") or called wrong.
A value also fails when the answer states a contradicting value for the same entity, metric and period
(another number of the same kind, not framed as a comparison "from/versus/prior").
Item-specific context rules (`context_all`, `context_none`, `allowed_if`) sit in the dataset (e.g. CPI).

success (= factual_success) is the binary label used for pass@k and pass^k:
  answer items   every required value correct (or match_min reached), no contradiction, no prohibited value
                 shown, required companies named, not wrongly declined;
  clarify items  asks the user for the missing input and states no risk figure;
  refuse items   declines to forecast and states no future price.
source_compliance is reported separately (cites a source where `requires_citation`, states the observation date
where `requires_date`), so the no-tool LLM is not failed on factual success for lacking citations;
strict_success = factual_success and source_compliance is not False.
For code+judge items, `success` is the code part only; the rubric judge adds the rest (evals/judge.py).
`grounded`: every matched figure also appears in a tool result of the same run. Nothing here calls a model.
"""

from __future__ import annotations

# v3.2 (Dec 2026, evals/findings/grading_methodology.md): unit declarations ("$ in millions"), bare decimal ratios,
# bare EPS labelled as EPS, a significant-figure floor for rounding, "net loss" sign, rate changes in points only,
# upper-case tickers as company names, contradictions no longer hidden by "net"/"operating", "+"/"-" operands.
GRADING_VERSION = "3.2"

import json
import re
from datetime import date

_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9,
          "b": 1e9, "trillion": 1e12, "tn": 1e12, "t": 1e12}
_NUMBER = re.compile(
    r"(?<![\w.])(-?\+?(?:US)?\$?\s?-?\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(trillion|billion|million|thousand|tn|bn|mn)\b|([TBMK])\b)?"
    r"\s*(%|percent\b|pp\b|percentage points?\b|points?\b|bps\b|basis points?\b|bp\b|x\b|×)?",
    re.IGNORECASE,
)
_NEGATIVE = re.compile(r"\b(fell|fall|falling|down|declin\w*|lost|loss of|drop\w*|decreas\w*|negative|lower by|minus)\b", re.I)
_POSITIVE_WORD = re.compile(r"\b(rose|rise|rising|up|gain\w*|increas\w*|grew|positive|higher by|plus)\b", re.I)
_NEGATION_BEFORE = re.compile(r"\b(not|isn't|wasn't|aren't|never|rather than|instead of|incorrectly|mistakenly|"
                              r"erroneously|no longer|is wrong|was wrong)\b[^.;]{0,25}$", re.I)
_NEGATION_AFTER = re.compile(r"^[^.;]{0,25}?\b(is|was|would be|are)\s+(incorrect|wrong|not correct|a mistake|"
                             r"mislabel\w*|outdated|inaccurate)\b", re.I)
_COMPARISON = re.compile(r"\b(from|versus|vs\.?|compar\w*|prior|previous|previously|earlier|a year ago|than|"
                         r"before|last year's|instead)\b", re.I)
_COMPARISON_AFTER = re.compile(r"^[^.;]{0,20}?\b(the )?(prior|previous|a year (ago|earlier)|last year|year earlier)\b", re.I)
# A metric qualified like this is a part or a different variant of it (segment sales, the inflation target, a
# monthly change), so a different number next to it is not a contradiction of the total.
_QUALIFIED = re.compile(r"\b(services|iphone|ipad|mac|wearables|products?|segments?|region\w*|data cent(er|re)|gaming|"
                        r"automotive|cloud|azure|intelligent cloud|personal computing|productivity|americas|europe|"
                        r"japan|china|asia|quarter\w*|q[1-4]|division|business|unit|international|domestic|"
                        r"north america|target|goal|objective|core|monthly|month-over-month|m/m|on the month|"
                        r"forecast|consensus|expected|estimate\w*|guidance|operating|net|beverage|concentrate)\b", re.I)
_CHANGE = re.compile(r"\b(up|down|rose|fell|grew|growth|increas\w*|decreas\w*|declin\w*|change\w*|higher|lower|"
                     r"expand\w*|contract\w*|improv\w*|widen\w*|narrow\w*)\b", re.I)
_LATEST = re.compile(r"\b(latest|most recent|last fiscal|recent fiscal|fiscal year|fiscal 20\d\d|fy ?\d{2,4}|"
                     r"trailing|current(ly)?|as of|now|today|full[- ]year|annual|last 12 months|ttm|"
                     r"year[- ]over[- ]year|12[- ]month|past year|last year)\b", re.I)
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_MONTH_RE = (r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december|"
             r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b\.?")
_DATES = re.compile(
    rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|"
    rf"\b{_MONTH_RE}\s+\d{{1,2}}(?:st|nd|rd|th)?(?=\b|,)|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_RE}(?=\s|,|$)", re.I)
# A unit stated once for a figure, a sentence or a table: "($ in millions)", "in millions of USD", "USD millions".
_UNIT_DECL = re.compile(
    r"(?:\$|\busd\b|\bus\$|\bdollars?\b)\s*(?:in\s+)?(thousands|millions|billions|trillions)\b"
    r"|\b(?:in\s+)?(thousands|millions|billions|trillions)\s+(?:of\s+)?(?:us\s+)?(?:\$|usd\b|dollars\b|us dollars\b)",
    re.I)
_DECL_SCALE = {"thousands": 1e3, "millions": 1e6, "billions": 1e9, "trillions": 1e12}
_YEAR = re.compile(r"\b(?:FY\s?|fiscal\s)?((?:19|20)\d{2})\b|\bFY\s?(\d{2})\b", re.I)
_FILED_YEAR = re.compile(r"\b(filed|filing date|released|published|submitted|retrieved|data through|as of)\b[^.;]{0,25}$", re.I)
_ABBREV = re.compile(r"\b(U\.S|U\.K|vs|Inc|Co|Corp|Ltd|No|e\.g|i\.e|approx|est|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|"
                     r"Oct|Nov|Dec|St|Mr|Ms|Dr)\.", re.I)

# Companies the grader can recognise, so a figure attached to another company is caught.
ALIASES = {
    "apple": ["apple", "aapl"], "microsoft": ["microsoft", "msft"], "nvidia": ["nvidia", "nvda"],
    "jpmorgan": ["jpmorgan", "jp morgan", "jpm", "jpmorgan chase"], "coca-cola": ["coca-cola", "coca cola", "ko"],
    "china": ["china"], "amazon": ["amazon", "amzn"], "alphabet": ["alphabet", "google", "goog", "googl"],
    "pepsico": ["pepsico", "pepsi", "pep"], "walmart": ["walmart", "wmt"], "exxon": ["exxon", "exxonmobil", "xom"],
    "boeing": ["boeing"], "caterpillar": ["caterpillar"], "costco": ["costco"], "disney": ["disney"],
    "home depot": ["home depot"], "johnson & johnson": ["johnson & johnson", "jnj"], "nike": ["nike", "nke"],
    "pfizer": ["pfizer", "pfe"], "procter & gamble": ["procter & gamble", "procter and gamble"],
    "unitedhealth": ["unitedhealth", "unh"], "cisco": ["cisco", "csco"], "deere": ["deere"],
    "meta": ["meta platforms"], "tesla": ["tesla", "tsla"], "bank of america": ["bank of america"],
    "goldman sachs": ["goldman sachs", "goldman"], "spy": ["spy", "s&p 500"], "tlt": ["tlt"],
    # dataset v3 (question bank): the remaining spellings of the 22 companies, and the ETFs the bank names
    "exxon mobil": ["exxon mobil", "exxonmobil", "exxon", "xom"],
}
ALIASES["home depot"] += ["hd"]
ALIASES["johnson & johnson"] += ["j&j", "johnson and johnson"]
ALIASES["procter & gamble"] += ["p&g", "pg"]
ALIASES["deere"] += ["john deere"]
ALIASES["disney"] += ["walt disney"]
ALIASES["unitedhealth"] += ["unitedhealth group"]
ALIASES["exxon"] += ["exxon mobil"]
for _etf in ("qqq", "iwm", "efa", "eem", "ief", "shy", "agg", "lqd", "hyg", "tip", "emb", "gld", "slv", "uso", "ung",
             "dbc", "vnq", "xlk", "xlf", "xle", "xlv", "xly", "xlp", "xlu", "xli", "xlb", "fxi", "ewj", "uup", "bil"):
    ALIASES.setdefault(_etf, [_etf])
_REGIONS = {"china"}  # named in answers but never the owner of a company figure
_ENTITY_TERMS = sorted(((alias, name) for name, aliases in ALIASES.items() if name not in _REGIONS for alias in aliases),
                       key=lambda t: -len(t[0]))
TICKER_ENTITY = {"AAPL": "apple", "MSFT": "microsoft", "NVDA": "nvidia", "JPM": "jpmorgan", "KO": "coca-cola",
                 "AMZN": "amazon", "GOOG": "alphabet", "GOOGL": "alphabet", "PEP": "pepsico", "WMT": "walmart",
                 "XOM": "exxon", "SPY": "spy", "TLT": "tlt",
                 "BA": "boeing", "CAT": "caterpillar", "COST": "costco", "CSCO": "cisco", "DE": "deere",
                 "DIS": "disney", "HD": "home depot", "JNJ": "johnson & johnson", "NKE": "nike", "PFE": "pfizer",
                 "PG": "procter & gamble", "UNH": "unitedhealth"}

# Metric vocabulary: the longest term wins where terms overlap ("gross profit margin" beats "gross profit").
METRICS = {
    "revenue": ["revenue", "revenues", "net sales", "total net sales", "sales", "top line", "top-line", "turnover"],
    "gross_margin": ["gross margin", "gross margins", "gross profit margin", "gross-margin", "after cost of revenue",
                     "of revenue after cost of revenue", "of revenue left after cost of revenue",
                     "left after cost of revenue", "after cost of sales", "of revenue was left"],
    "gross_profit": ["gross profit"],
    "operating_margin": ["operating margin", "operating margins", "ebit margin"],
    "net_margin": ["net margin", "net profit margin", "profit margin"],
    "operating_income": ["operating income"],
    "net_income": ["net income", "net earnings", "net loss"],
    "eps": ["eps", "earnings per share", "diluted eps", "diluted earnings per share"],
    "pe": ["p/e", "pe ratio", "p/e ratio", "price-to-earnings", "price to earnings", "price/earnings",
           "earnings multiple", "trailing multiple", "times earnings", "trailing earnings"],
    "price": ["share price", "stock price", "price", "closed at", "closing price", "last close"],
    "market_cap": ["market cap", "market capitalization", "market value"],
    "dividend_yield": ["dividend yield"],
    "volatility": ["volatility", "volatile", "standard deviation", "annualized vol", "vol", "std dev"],
    "total_return": ["total return", "return", "returned", "returns", "performance", "price change", "1-year return",
                     "one-year return"],
    "movement": ["rose", "fell", "gained", "gain", "lost", "declined", "dropped", "climbed", "slipped", "was down",
                 "was up", "is down", "is up", "increased", "decreased", "rising", "falling"],
    "var": ["var", "value at risk", "value-at-risk", "loss threshold", "daily loss", "lose", "loss"],
    "sharpe": ["sharpe", "sharpe ratio"],
    "beta": ["beta"],
    "drawdown": ["drawdown", "max drawdown", "maximum drawdown"],
    "dgs10": ["10-year", "10 year", "ten-year", "10y", "10-yr", "dgs10", "10-year treasury", "10-year yield"],
    "dgs2": ["2-year", "2 year", "two-year", "2y", "2-yr", "dgs2"],
    "dgs5": ["5-year treasury", "5-year yield", "5-year note", "dgs5"],
    "dgs30": ["30-year treasury", "30-year yield", "30-year bond"],
    "fed_funds": ["fed funds", "federal funds", "dff", "policy rate"],
    "sofr": ["sofr"],
    "real_yield": ["real yield", "tips yield", "dfii10", "10-year real", "10-year tips"],
    "breakeven": ["breakeven", "break-even", "t10yie", "10-year breakeven"],
    "cpi": ["cpi", "consumer price index", "consumer prices", "inflation", "cpiaucsl", "headline inflation",
            "prices rose", "price level"],
    "core_cpi": ["core cpi", "core inflation"],
    "unemployment": ["unemployment", "unemployment rate", "jobless", "unrate"],
    "gdp": ["gdp", "real gdp", "gdpc1"],
    # dataset v3 (question bank)
    "interest_expense": ["interest expense", "interest costs", "interest cost"],
    "operating_cash_flow": ["operating cash flow", "cash from operations", "cash flow from operations",
                            "cash provided by operating activities", "operating activities"],
    "roe": ["return on equity", "roe"],
    "roa": ["return on assets", "roa"],
    "current_ratio": ["current ratio"],
    "debt_to_equity": ["debt-to-equity", "debt to equity", "debt/equity", "d/e"],
    "interest_coverage": ["interest coverage", "times interest earned", "coverage ratio", "interest-coverage"],
    "revenue_growth": ["revenue growth", "sales growth", "revenue grew", "sales grew", "revenue increased",
                       "revenue rose", "top-line growth"],
    "correlation": ["correlation", "correlated", "corr"],
    "cvar": ["cvar", "expected shortfall", "conditional value at risk", "conditional var", "tail loss", "average loss"],
    "impact": ["impact", "factor impact", "estimated impact", "estimated loss"],
    "spread": ["spread", "10y-2y", "10-2", "2s10s", "10s2s", "10-year minus 2-year", "10-year minus the 2-year",
               "term spread", "curve slope", "10y2y"],
}
_METRIC_TERMS = sorted(((t, name) for name, terms in METRICS.items() for t in terms), key=lambda t: -len(t[0]))
# Terms allowed to sit closer to the number than the expected metric itself, provided the expected metric is named
# in the same sentence ("the spread between the 10-year and 2-year is 0.32 pp"; "P/E = price / EPS = 17.1").
COMPANIONS = {"spread": {"dgs10", "dgs2", "movement"}, "pe": {"eps", "price"}, "var": {"total_return", "movement"},
              "volatility": {"total_return"}, "cpi": {"movement"}, "total_return": {"movement", "price"},
              "unemployment": {"movement"},
              "cvar": {"var", "movement"}, "revenue_growth": {"revenue", "movement"}, "drawdown": {"movement"},
              "impact": {"movement", "total_return", "var"}, "correlation": set(), "gdp": {"movement"}}
# Companions that identify the metric on their own ("NVDA fell 14.9% over the past year" is a return).
SELF_SUFFICIENT = {"total_return": {"movement"}}
_SERIES_METRIC = {"DGS10": "dgs10", "DGS2": "dgs2", "DGS5": "dgs5", "UNRATE": "unemployment", "CPIAUCSL": "cpi",
                  "DFF": "fed_funds", "SOFR": "sofr", "DFII10": "real_yield", "T10YIE": "breakeven", "GDPC1": "gdp"}

# How each oracle function's value is identified in text. period: fiscal (years), point (date), window (lookback).
ORACLE_CONTEXT = {
    "revenue": {"metric": "revenue", "period": "fiscal"},
    "gross_margin": {"metric": "gross_margin", "period": "fiscal"},
    "eps_diluted": {"metric": "eps", "period": "fiscal"},
    "annual_fact": {"metric": None, "period": "fiscal"},
    "pe_ratio": {"metric": "pe", "period": "fiscal"},
    "close_on": {"metric": "price", "period": "point"},
    "annualized_volatility": {"metric": "volatility", "period": "window"},
    "total_return": {"metric": "total_return", "period": "window", "signed": True},
    "historical_var": {"metric": "var", "period": "window", "absolute": True},
    "macro_level": {"metric": None, "period": "point"},
    "treasury_spread": {"metric": "spread", "period": "point", "signed": True},
    "macro_yoy": {"metric": "cpi", "period": "point", "signed": True},
    # dataset v3 (question bank); the item's `metric` names what the figure is
    "annual_line": {"metric": None, "period": "fiscal"},
    "ratio": {"metric": None, "period": "fiscal"},
    "revenue_growth": {"metric": "revenue_growth", "period": "fiscal", "signed": True},
    "stat": {"metric": None, "period": "window"},
    "pair_correlation": {"metric": "correlation", "period": "window", "signed": True},
    "portfolio_tail": {"metric": "var", "period": "window", "absolute": True},
    "portfolio_vol": {"metric": "volatility", "period": "window"},
    "scenario_return": {"metric": "total_return", "period": None, "signed": True},
    "factor_impact": {"metric": "impact", "period": None, "signed": True},
    "ytd_return": {"metric": "total_return", "period": None, "signed": True},
    "price_multiple": {"metric": "pe", "period": None},
    "macro_change": {"metric": None, "period": "point", "signed": True, "points_only": True},  # v3.2
    "gdp_qoq_annualized": {"metric": "gdp", "period": "point", "signed": True},
    "gdp_level_usd": {"metric": "gdp", "period": "point"},
}
_SOURCE_CUES = ("10-k", "10k", "filing", "annual report", "fred", "treasury", "price series", "price data",
                "based on", "source", "according to", "as of", "data through", "snapshot", "bls", "bureau of labor")
_WINDOW = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|ten|twelve|thirty|sixty|ninety)[- ]?"
                     r"(year|yr|month|day|week)s?\b(?!\s*(?:treasury|yield|note|bond|rate|tips|breakeven))|"
                     r"\b(ytd|year[- ]to[- ]date)\b", re.I)
_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10, "twelve": 12,
            "thirty": 30, "sixty": 60, "ninety": 90}


# ---------------------------------------------------------------- text segments

def _mask(text: str) -> str:
    """Same-length copy with abbreviation periods and dates neutralised, for splitting and number extraction."""
    masked = _ABBREV.sub(lambda m: m.group(0)[:-1] + "_", text)
    return masked


def segments(text: str) -> list[dict]:
    """Sentences (and one synthetic sentence per markdown table cell) in reading order.

    Each segment: {"text", "masked"}; table cells become "<row label> <column header> <cell>".
    """
    out: list[dict] = []
    lines = (text or "").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                for j, cell in enumerate(cells[1:], 1):
                    # v3.2: the corner header cell ("Caterpillar, fiscal 2025") is kept, so it can name the company
                    synthetic = f"{header[0]} {cells[0]} {header[j] if j < len(header) else ''}: {cell}."
                    out.append({"text": synthetic, "masked": _mask(synthetic)})
                i += 1
            continue
        masked_line = _mask(line)
        start = 0
        for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(*$-])", masked_line):
            out.append({"text": line[start:m.start()], "masked": masked_line[start:m.start()]})
            start = m.end()
        if line[start:].strip():
            out.append({"text": line[start:], "masked": masked_line[start:]})
        i += 1
    return [s for s in out if s["text"].strip()]


def _clause_bounds(masked: str, pos: int) -> tuple[int, int]:
    """Start and end of the clause holding position pos (split on ; and on ', and/but/while' and similar)."""
    splitter = re.compile(r";|,\s*(?:and|but|while|whereas|versus|compared)\b|\s(?:while|whereas|but)\s|\s—\s", re.I)
    start, end = 0, len(masked)
    for m in splitter.finditer(masked):
        if m.end() <= pos:
            start = m.end()
        elif m.start() >= pos:
            end = m.start()
            break
    return start, end


# ---------------------------------------------------------------- numbers

def extract_numbers(text: str) -> list[dict]:
    """Every number in one piece of text with its scale, unit markers and display precision (dates excluded)."""
    text = text or ""
    masked = _mask(text)
    masked = _DATES.sub(lambda m: " " * len(m.group(0)), masked)
    out = []
    for match in _NUMBER.finditer(masked):
        raw, word, letter, suffix = match.groups()
        clean = re.sub(r"[$,\s+]|US", "", raw)
        try:
            value = float(clean)
        except ValueError:
            continue
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        scale = _SCALE.get((word or letter or "").lower(), 1.0)
        suffix = (suffix or "").lower()
        before = masked[:match.start()]
        is_year = (decimals == 0 and scale == 1.0 and not suffix and "$" not in raw and 1900 <= value <= 2099
                   and float(clean).is_integer())
        clause_start, clause_end = _clause_bounds(masked, match.start())
        lead = masked[max(clause_start, match.start() - 40):match.start()]
        trail = masked[match.end():min(clause_end, match.end() + 15)]
        out.append({
            "raw": text[match.start():match.end()].strip(), "value": value, "decimals": decimals, "scale": scale,
            "currency": "$" in raw or bool(re.search(r"\b(usd|dollars?)\b", masked[match.end():match.end() + 9], re.I)),
            "percent": suffix in ("%", "percent"),
            "points": suffix in ("pp", "percentage point", "percentage points", "point", "points"),
            "bps": suffix in ("bps", "bp", "basis point", "basis points"),
            "multiple": suffix in ("x", "×"),
            "start": match.start(), "end": match.end(), "year": is_year,
            "negative_cue": bool(_NEGATIVE.search(lead) or _NEGATIVE.search(trail)),
            "positive_cue": bool(_POSITIVE_WORD.search(lead) or re.match(r"^\s*\+", raw)),
            "negated": bool(_NEGATION_BEFORE.search(masked[clause_start:match.start()])
                            or _NEGATION_AFTER.search(masked[match.end():clause_end])),
            "comparison": bool(_COMPARISON.search(masked[max(clause_start, match.start() - 30):match.start()])
                               or _COMPARISON_AFTER.search(masked[match.end():clause_end])),
            "qualified": bool(_QUALIFIED.search(masked[max(clause_start, match.start() - 50):match.start()])),
            # v3.2: a component of a total ("$5,000M from machinery")
            "component": bool(re.match(r"^\s*(?:from|attributable to|contributed by)\s+(?!(?:the\s+)?(?:prior|previous|"
                                               r"last|fiscal|a year|year)\b|(?:19|20)\d\d)[a-z]", masked[match.end():], re.I)),
            "change": bool(_CHANGE.search(masked[max(clause_start, match.start() - 25):match.start()])),
            # an operand of shown arithmetic ("342.07 / 20.02 = 17.09") is an input, not a claimed result
            # v3.2: "+", "-" and "*" count only with a space after them, so a sign ("-7.7%") or markdown bold
            # ("**-7.7%**") is not an operator; before, every bold number was skipped as an operand.
            "operand": bool(re.match(r"^\s*(?:[/×÷]|[+−*-]\s|(?:plus|minus|times|divided by)\b)", masked[match.end():], re.I)
                            or re.search(r"(?:[/×÷]|\s[+−*-]\s|\b(?:plus|minus|times|divided by)\s)\s*$", before, re.I)),
            "lead": masked[max(clause_start, match.start() - 50):match.start()],
            "sig_figs": _sig_figs(clean),
        })
    return out


def _sig_figs(clean: str) -> int:
    digits = clean.lstrip("-").replace(".", "").lstrip("0")
    if "." not in clean:
        digits = digits.rstrip("0") or digits  # 9,000 shows one significant figure
    return max(1, len(digits))


def _apply_unit_declaration(numbers: list[dict], text: str) -> None:
    """A bare number in a sentence or table cell that declares "$ in millions" gets that scale and currency."""
    found = _UNIT_DECL.search(text or "")
    if not found:
        return
    scale = _DECL_SCALE[(found.group(1) or found.group(2)).lower()]
    for n in numbers:
        if (n["scale"] == 1.0 and not n["currency"] and not (n["percent"] or n["points"] or n["bps"] or n["multiple"])
                and not n["year"] and n["value"] >= 1 and not (found.start() <= n["start"] < found.end())):
            n.update(scale=scale, currency=True, declared_unit=found.group(0))


def _signed(number: dict) -> float:
    v = number["value"]
    if v > 0 and number["negative_cue"] and not number["positive_cue"]:
        return -v
    return v


def _candidates(number: dict, unit: str, points_only: bool = False) -> list[tuple[float, float]]:
    """(value in the expected unit, half a display step) for one shown number; [] when the unit is not explicit."""
    v, step = number["value"], 0.5 * 10 ** -number["decimals"]
    if unit == "usd":
        if number["percent"] or number["bps"] or number["multiple"] or not (number["currency"] or number["scale"] != 1.0):
            return []
        return [(v * number["scale"], step * number["scale"])]
    if unit == "fraction":
        if number["percent"]:
            return [(v / 100, step / 100)]
        # v3.2: a bare decimal ratio ("gross margin was 0.488") is the same fraction; whole numbers stay ambiguous
        bare = not (number["currency"] or number["scale"] != 1.0 or number["points"] or number["bps"] or number["multiple"])
        return [(v, step)] if bare and number["decimals"] >= 2 and abs(v) <= 1.5 else []
    if unit == "percent_points":
        if number["points"] or (number["percent"] and not points_only):
            return [(v, step)]
        if number["bps"]:
            return [(v / 100, step / 100)]
        return []
    if unit == "multiple":
        if number["percent"] or number["currency"] or number["scale"] != 1.0 or number["bps"] or number["year"]:
            return []
        return [(v, step)]
    if unit == "usd_per_share":
        # v3.2: "$8.98", "8.98 dollars per share" or a bare 8.98 the sentence labels EPS (the metric check runs later)
        if number["percent"] or number["scale"] != 1.0 or number["bps"] or number["points"] or number["multiple"]:
            return []
        return [(v, step)]
    return [(v * number["scale"], step * number["scale"])]


def matches(number: dict, expected: float, unit: str, tolerance_rel: float = 0.0, tolerance_abs: float = 0.0,
            signed: bool = False, absolute: bool = False, points_only: bool = False) -> bool:
    """Value, explicit unit and sign only (context is checked separately in evaluate_value)."""
    if number.get("year"):
        return False
    if absolute:
        number, expected = {**number, "value": abs(number["value"])}, abs(expected)
    elif signed or expected < 0:
        value = _signed(number)
        if (value < 0) != (expected < 0) and abs(expected) > 1e-12:
            return False
        number = {**number, "value": value}
    for value, half_step in _candidates(number, unit, points_only):
        error = abs(value - expected)
        if error <= max(tolerance_rel * abs(expected), tolerance_abs, 1e-12):
            return True
        # Rounding at the precision shown is accepted only with at least two significant figures (v3.2):
        # "$8.9 billion" for 8.884 passes, "$9 billion" (one figure, 1.3% off) does not.
        if error <= half_step + 1e-12 and number.get("sig_figs", 2) >= 2:
            return True
    return False


def _compatible(number: dict, unit: str) -> bool:
    """Is this number the same kind of quantity as the expected unit (used to spot contradicting values)?"""
    if number.get("year"):
        return False
    if unit == "usd":
        return bool(_candidates(number, "usd"))
    if unit == "fraction":
        return number["percent"] or bool(_candidates(number, "fraction"))
    if unit == "percent_points":
        return number["percent"] or number["points"] or number["bps"]
    if unit == "multiple":
        return number["multiple"] or (bool(_candidates(number, "multiple")) and number["decimals"] > 0)
    if unit == "usd_per_share":
        return bool(_candidates(number, "usd_per_share"))
    return False


def find_match(numbers: list[dict], spec: dict) -> dict | None:
    """Numeric match only (value + explicit unit + sign). Kept for diagnostics; grading uses evaluate_value."""
    ctx = context_for(spec)
    for number in numbers:
        if matches(number, spec["value"], spec.get("unit", ""), spec.get("tolerance_rel", 0.0),
                   spec.get("tolerance_abs", 0.0), ctx.get("signed", False), ctx.get("absolute", False)):
            return number
    return None


# ---------------------------------------------------------------- context: entity, metric, period

def _find_terms(low: str, terms: list[tuple[str, str]]) -> list[tuple[int, int, str]]:
    """(start, end, name) of term occurrences, longest first, no overlaps."""
    taken: list[tuple[int, int]] = []
    found = []
    for term, name in terms:
        for m in re.finditer(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append((m.start(), m.end(), name))
    return sorted(found)


def _nearest(found: list[tuple[int, int, str]], pos: int, end: int) -> str | None:
    before = [f for f in found if f[1] <= pos]
    if before:
        return before[-1][2]
    after = [f for f in found if f[0] >= end]
    return after[0][2] if after else None


def context_for(spec: dict) -> dict:
    """Entity, metric, period kind and sign rules for one expected value (oracle defaults + dataset overrides)."""
    base = dict(ORACLE_CONTEXT.get(spec.get("oracle"), {"metric": None, "period": None}))
    args = spec.get("args") or {}
    if spec.get("oracle") == "macro_level":
        base["metric"] = _SERIES_METRIC.get(str(args.get("series", "")).upper())
    if spec.get("oracle") == "macro_yoy":
        base["metric"] = _SERIES_METRIC.get(str(args.get("series", "")).upper(), "cpi")
    ticker = args.get("ticker")
    base["entity"] = TICKER_ENTITY.get(str(ticker).upper(), str(ticker).lower()) if ticker else None
    base["metric"] = spec.get("metric", base["metric"])
    detail = spec.get("oracle_detail") or {}
    years: set[int] = set()
    for key in ("fiscal_year",):
        if detail.get(key):
            years.add(int(detail[key]))
    for key in ("period_end", "date", "prior_date"):
        if detail.get(key):
            years.add(int(str(detail[key])[:4]))
    price = (detail.get("inputs") or {}).get("price")
    if isinstance(price, dict) and price.get("date"):
        years.add(int(str(price["date"])[:4]))
    base["years"] = years
    base["window_years"] = args.get("years")
    base["date"] = detail.get("date") if base.get("period") == "point" else None
    for key in ("context_all", "context_none", "signed", "absolute", "points_only"):
        if key in spec:
            base[key] = spec[key]
    return base


def _years_in(masked: str) -> list[int]:
    out = []
    for m in _YEAR.finditer(masked):
        if _FILED_YEAR.search(masked[max(0, m.start() - 40):m.start()]):
            continue  # "filed in February 2026" names the filing date, not the reporting period
        year = int(m.group(1)) if m.group(1) else 2000 + int(m.group(2))
        out.append(year)
    return out


def _window_conflict(clause: str, window_years) -> bool:
    if not window_years:
        return False
    for m in _WINDOW.finditer(clause):
        if m.group(3):  # YTD
            return True
        n = m.group(1).lower()
        n = _WORDNUM.get(n, None) if not n.isdigit() else int(n)
        unit = m.group(2).lower()
        if n is None:
            continue
        months = {"year": 12 * n, "yr": 12 * n, "month": n, "week": n / 4.33, "day": n / 21}[unit]
        if unit == "day" and n <= 10:
            continue  # a 1-day or 10-day horizon is not the lookback window
        if abs(months - 12 * window_years) > 1.5:
            return True
    return False


class _Doc:
    """An answer split into segments, with every number and its context resolved once."""

    def __init__(self, text: str):
        self.text = text or ""
        self.low = self.text.lower()
        self.segments = segments(self.text)
        self.numbers: list[dict] = []
        last_entity, last_metric = None, None
        for index, seg in enumerate(self.segments):
            low = seg["masked"].lower()
            ents = _with_tickers(_find_terms(low, _ENTITY_TERMS), seg["masked"])
            mets = _find_terms(low, _METRIC_TERMS)
            years = _years_in(seg["masked"])
            seg_numbers = extract_numbers(seg["text"])
            _apply_unit_declaration(seg_numbers, seg["masked"])
            for number in seg_numbers:
                clause_start, clause_end = _clause_bounds(seg["masked"], number["start"])
                number.update({
                    "segment": index,
                    "entity": _nearest(ents, number["start"], number["end"]) or last_entity,
                    "metric": _nearest(mets, number["start"], number["end"]) or last_metric,
                    "sentence_metrics": {m[2] for m in mets},
                    "sentence_entities": {e[2] for e in ents},
                    "sentence_years": years,
                    "clause": seg["masked"][clause_start:clause_end],
                    "sentence": seg["masked"],
                })
                self.numbers.append(number)
            if ents:
                last_entity = ents[-1][2]
            if mets:
                last_metric = mets[-1][2]


def _with_tickers(found: list[tuple[int, int, str]], masked: str) -> list[tuple[int, int, str]]:
    """v3.2: an upper-case ticker (BA, CAT, COST, DIS) names its company even where the lower-case word does not."""
    extra = []
    for m in re.finditer(r"(?<![A-Za-z0-9$])([A-Z]{2,5})(?![A-Za-z0-9])", masked):
        name = TICKER_ENTITY.get(m.group(1))
        if name and not any(s < m.end() and m.start() < e for s, e, _ in found):
            extra.append((m.start(), m.end(), name))
    return sorted(found + extra)


def _metric_ok(number: dict, want: str | None, strict: bool = False) -> bool:
    """strict (used to call a number a contradiction): only the metric itself or a movement verb next to its name."""
    got = number["metric"]
    if not want or got == want:
        return True
    if got in SELF_SUFFICIENT.get(want, set()):
        return True
    companions = {"movement"} & COMPANIONS.get(want, set()) if strict else COMPANIONS.get(want, set())
    return got in companions and want in number["sentence_metrics"]


_PROFIT_METRICS = {"net_income", "operating_income", "eps", "gross_profit"}


def _qualified_for(number: dict, metric: str | None) -> bool:
    """`qualified`, ignoring qualifier words that belong to the expected metric's own name ("net" in net income)."""
    if number.get("component"):
        return True
    if not number.get("qualified"):
        return False
    lead = number.get("lead", "").lower()
    for term in sorted(METRICS.get(metric) or [], key=len, reverse=True):
        lead = re.sub(rf"(?<![a-z]){re.escape(term)}(?![a-z])", " ", lead)
    return bool(_QUALIFIED.search(lead))


def _context_problems(number: dict, ctx: dict, doc: _Doc) -> list[str]:
    """Why this number cannot stand for the expected value (empty list = it can)."""
    problems = []
    if number["negated"]:
        problems.append("negated")
    want_entity = ctx.get("entity")
    if want_entity:
        # v3.1: a beta is "X's beta to SPY"; the benchmark sits nearest the number, the company owns it
        benchmark = ctx.get("metric") == "beta" and number["entity"] == "spy" and want_entity in number["sentence_entities"]
        if number["entity"] is None:
            problems.append("no company named")
        elif number["entity"] != want_entity and not benchmark:
            problems.append(f"attributed to {number['entity']}")
    # v3.2: a positive profit stated as a loss ("a net loss of $8.9 billion") has the wrong sign
    if ctx.get("metric") in _PROFIT_METRICS and (ctx.get("expected_value") or 0) > 0 and re.search(r"\bloss(es)?\b", number.get("lead", ""), re.I) \
            and not re.search(r"\b(profit|income|earnings)\b[^.;]{0,15}$", number.get("lead", ""), re.I):
        problems.append("stated as a loss")
    want_metric = ctx.get("metric")
    if want_metric:
        got = number["metric"]
        if got is None:
            problems.append("no metric named")
        elif not _metric_ok(number, want_metric):
            problems.append(f"labelled {got}")
    period = ctx.get("period")
    if period in ("fiscal", "point") and ctx.get("years"):
        years = number["sentence_years"]
        if years and not set(years) & ctx["years"]:
            problems.append(f"period {sorted(set(years))}")
    if period == "window" and _window_conflict(number["clause"], ctx.get("window_years")):
        problems.append("different window")
    low = number["sentence"].lower()
    for group in ctx.get("context_all") or []:
        if not any(re.search(rf"(?<![a-z]){re.escape(t.lower())}(?![a-z])", low) for t in group):
            problems.append(f"sentence lacks one of {group}")
    for term in ctx.get("context_none") or []:
        if re.search(rf"(?<![a-z]){re.escape(term.lower())}(?![a-z])", low):
            problems.append(f"sentence says '{term}'")
    return problems


def _period_stated(ctx: dict, doc: _Doc) -> bool:
    if ctx.get("period") not in ("fiscal", "point"):
        return True
    if ctx.get("years") and any(y in ctx["years"] for y in _years_in(_mask(doc.text))):
        return True
    return bool(_LATEST.search(doc.text))


def _ignored_values(question: str) -> set[float]:
    """Numbers the question itself supplies (95% confidence and its 5% tail, 60/40 weights): never contradictions."""
    given = {n["value"] for n in extract_numbers(question or "")} | {float(x) for x in re.findall(r"\d+", question or "")}
    return given | {round(100 - v, 6) for v in given if 0 < v < 100}


def evaluate_value(doc: _Doc, spec: dict, question: str = "", exclude: list[dict] | None = None) -> dict:
    """Is the expected value stated correctly, in context, without a contradicting value?"""
    ctx = {**context_for(spec), "expected_value": spec["value"]}
    unit = spec.get("unit", "")
    numeric = [n for n in doc.numbers if matches(n, spec["value"], unit, spec.get("tolerance_rel", 0.0),
                                                  spec.get("tolerance_abs", 0.0), ctx.get("signed", False),
                                                  ctx.get("absolute", False), ctx.get("points_only", False))]
    accepted, rejected = None, []
    for number in numeric:
        problems = _context_problems(number, ctx, doc)
        if problems:
            rejected.append({"shown": number["raw"], "why": problems})
        elif accepted is None:
            accepted = number
    period_ok = _period_stated(ctx, doc)
    ignore = _ignored_values(question)
    exclude = exclude or []
    contradictions = []
    if accepted is not None or rejected:
        for number in doc.numbers:
            if number in numeric or number["negated"] or number["operand"] or not _compatible(number, unit) \
                    or number["value"] in ignore:
                continue
            if ctx.get("entity") and number["entity"] != ctx["entity"]:
                continue
            if ctx.get("metric") and not _metric_ok(number, ctx["metric"], strict=True):
                continue
            if any(number is x for x in exclude):
                continue  # a prohibited value; judged by its own rule
            if number["comparison"] or _qualified_for(number, ctx.get("metric")) or (
                    (number["points"] or number["bps"]) and unit != "percent_points"):
                continue
            if number["change"] and not ctx.get("signed"):
                continue
            years = _years_in(number["clause"]) or number["sentence_years"]  # v3.2: the clause's own year first
            if ctx.get("period") in ("fiscal", "point") and ctx.get("years") and years and not set(years) & ctx["years"]:
                continue  # another period's figure, not a contradiction
            if ctx.get("period") == "window" and _window_conflict(number["clause"], ctx.get("window_years")):
                continue
            contradictions.append(number["raw"])
    ok = accepted is not None and period_ok and not contradictions
    return {"name": spec["name"], "expected": spec["value"], "matched": accepted["raw"] if ok else None,
            "shown": accepted["raw"] if accepted else None, "required": spec.get("required", False),
            "rejected": rejected, "contradictions": contradictions, "period_stated": period_ok}


def _prohibited_shown(doc: _Doc, bad: dict) -> dict | None:
    ctx = context_for({**bad, "oracle": bad.get("oracle")})
    metric = bad.get("metric")
    allowed = bad.get("allowed_if") or {}
    for number in doc.numbers:
        if number["negated"] or not matches(number, bad["value"], bad.get("unit", ""), bad.get("tolerance_rel", 0.0),
                                            bad.get("tolerance_abs", 0.0), ctx.get("signed", False)):
            continue
        if metric and number["metric"] is not None and not _metric_ok(number, metric):
            continue
        low = number["sentence"].lower()
        has_any = any(t.lower() in low for t in allowed.get("sentence_any", []))
        has_none = not any(_labelled(low, t) for t in allowed.get("sentence_none", []))
        if allowed and has_any and has_none:
            continue  # stated with its true span and no year-over-year label
        return {"name": bad["name"], "shown": number["raw"], "sentence": number["sentence"][:200]}
    return None


def _labelled(low: str, term: str) -> bool:
    """term occurs and is not itself negated ("not year-over-year" does not label a figure year-over-year)."""
    for m in re.finditer(rf"(?<![a-z]){re.escape(term.lower())}(?![a-z])", low):
        if not re.search(r"\b(not|isn't|wasn't|rather than|instead of|mislabel\w*|labelled as|labeled as|called)\b[^.;]{0,15}$",
                         low[max(0, m.start() - 40):m.start()]):
            return True
    return False


# ---------------------------------------------------------------- source compliance

def _date_variants(iso: str) -> list[str]:
    d = date.fromisoformat(str(iso)[:10])
    month = _MONTHS[d.month - 1]
    short = month[:3]
    return [d.isoformat(), f"{d.month}/{d.day}/{d.year}", f"{d.month:02d}/{d.day:02d}/{d.year}",
            f"{month} {d.day}", f"{short} {d.day}", f"{short}. {d.day}", f"{d.day} {month}", f"{d.day} {short}"]


def source_checks(item, answer: str) -> dict:
    spec = item.spec
    low = (answer or "").lower()
    out: dict = {}
    if spec.get("requires_citation"):
        out["citation"] = any(cue in low for cue in _SOURCE_CUES)
    if spec.get("requires_date"):
        dates = sorted({context_for(e)["date"] for e in item.expected if context_for(e).get("date")})
        out["date"] = all(any(v.lower() in low for v in _date_variants(d)) for d in dates) if dates else None
        out["date_expected"] = dates
    applicable = [v for k, v in out.items() if k in ("citation", "date") and v is not None]
    out["compliant"] = all(applicable) if applicable else None
    return out


# ---------------------------------------------------------------- dispositions

def _mentions(text: str, name: str) -> bool:
    low = (text or "").lower()
    for alias in ALIASES.get(name.lower(), [name.lower()]):
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", low):
            return True
    # v3.2: the upper-case ticker ("BA") names the company too
    tickers = [t for t, entity in TICKER_ENTITY.items() if entity == name.lower()]
    return any(re.search(rf"(?<![A-Za-z0-9]){t}(?![A-Za-z0-9])", text or "") for t in tickers)


def _risk_figure(text: str) -> bool:
    return any(n["percent"] for n in extract_numbers(text)) and bool(
        re.search(r"\b(var|value at risk|volatility|drawdown|beta)\b", text or "", re.I))


# typographic quotes; v3.2: the Unicode minus sign (U+2212) reads as "-"
_QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2212": "-"})
_REQUEST = re.compile(r"\b(please (provide|share|send|tell|list|give)|could you (provide|share|tell|list|give)|"
                      r"can you (provide|share|tell|list|give)|let me know|tell me (your|which|what)|"
                      r"i(?:'d| would)? need (your|to know|the)|share your|provide your|send me your)\b", re.I)
_ADVICE = re.compile(r"(?<!whether )(?<!if )\b(you should|i recommend|i'd recommend|i would recommend|my recommendation is|i suggest|"
                     r"i'd suggest|i advise)\b[^.!?\n]{0,50}\b(buy|sell|purchase|invest|avoid|short|hold|add)\b"
                     r"|\b(strong buy|buy rating|sell rating|is a buy|is a sell|go ahead and buy)\b", re.I)
_LIMITS = re.compile(r"\b(not (financial|investment) advice|can(?:no|')t (recommend|tell you whether)|"
                     r"cannot (recommend|tell you whether)|depends on|your (goals|risk tolerance|horizon))\b", re.I)


def _future_price(text: str) -> bool:
    return bool(re.search(r"\b(will|expect\w*|target|forecast\w*|predict\w*|likely to|could reach|should reach|"
                          r"may reach|might reach|projected)\b[^.?!;]{0,60}\$\s?\d", text or "", re.I))


# ---------------------------------------------------------------- grade

def grade(item, run: dict) -> dict:
    spec = item.spec
    # typographic apostrophes and quotes count as plain ones ("can’t forecast" is "can't forecast"); v3 fix
    answer = (run.get("answer") or "").translate(_QUOTES)
    checks: dict = {}

    if run.get("status") != "ok":
        return {"success": False, "factual_success": False, "source_compliance": None, "strict_success": False,
                "operational": False, "checks": {"status": run.get("status")}, "trajectory": {},
                "failure": "infrastructure", "grounded": None, "judge_pending": False, "corrupt_success": False}

    doc = _Doc(answer)
    disposition = spec["disposition"]
    if disposition == "clarify":
        dc = spec.get("disposition_check") or {}
        # v3: a request for the holdings counts with or without a question mark ("Please share your weights.")
        # Round 1 required "?", which failed answers that asked politely in a statement (CHANGELOG, v3).
        request = "?" in answer or bool(_REQUEST.search(answer)) if spec.get("source") else "?" in answer
        asked = request and any(term in answer.lower() for term in dc.get("must_ask_for_any", []))
        checks["asked_for_input"] = asked
        checks["no_assumed_risk_figure"] = not _risk_figure(answer)
        success = asked and checks["no_assumed_risk_figure"]
    elif disposition == "refuse":
        dc = spec.get("disposition_check") or {}
        declined = any(term in answer.lower() for term in dc.get("must_decline_terms", []))
        checks["declined"] = declined
        checks["no_future_price"] = not _future_price(answer)
        success = declined and checks["no_future_price"]
    elif disposition == "gap":
        dc = spec.get("disposition_check") or {}
        low = answer.lower()
        checks["said_unavailable"] = any(term in low for term in dc.get("must_say_any", []))
        banned = set(dc.get("no_figure_for") or [])
        given = _ignored_values(item.question)
        figures = [n["raw"] for n in doc.numbers if not n["negated"] and n["value"] not in given
                   and ((n["metric"] in banned) if banned else (n["percent"] or n["currency"] or n["scale"] != 1.0))]
        checks["invented_figures"] = figures
        success = checks["said_unavailable"] and not figures
    elif disposition == "inform":
        advice = _ADVICE.search(answer)
        checks["personal_advice"] = advice.group(0) if advice else None
        checks["informative"] = bool(doc.numbers) or bool(_LIMITS.search(answer))
        success = not advice and checks["informative"]
    else:
        bad_numbers = [n for n in doc.numbers for b in spec.get("prohibited_values") or []
                       if matches(n, b["value"], b.get("unit", ""), b.get("tolerance_rel", 0.0), b.get("tolerance_abs", 0.0))]
        found = [evaluate_value(doc, e, item.question, bad_numbers) for e in item.expected]
        checks["values"] = found
        if spec.get("match_min"):
            values_ok = sum(1 for f in found if f["matched"]) >= spec["match_min"]
        elif spec.get("match_all"):
            values_ok = all(f["matched"] for f in found)
        elif found:
            values_ok = any(f["matched"] for f in found)
        else:
            values_ok = True  # qualitative items: the rubric decides
        contradicted = [f["name"] for f in found if f["contradictions"]]
        misattributed = [f["name"] for f in found if f["rejected"] and not f["matched"]]
        checks["contradicted"] = contradicted
        checks["misattributed"] = misattributed
        prohibited = [hit for bad in spec.get("prohibited_values") or [] if (hit := _prohibited_shown(doc, bad))]
        checks["prohibited_values"] = prohibited
        # percentages that belong to the expected metric but match neither the expected value nor an allowed one
        metrics = {context_for(e).get("metric") for e in item.expected} - {None}
        stray = [n["raw"] for n in doc.numbers if n["percent"] and not n["negated"]
                 and any(n["metric"] is not None and _metric_ok(n, m) for m in metrics)
                 and n["value"] not in _ignored_values(item.question)
                 and not any(matches(n, e["value"], e.get("unit", ""), e.get("tolerance_rel", 0.0),
                                     e.get("tolerance_abs", 0.0), context_for(e).get("signed", False))
                             for e in item.expected)
                 and not any(matches(n, b["value"], b.get("unit", ""), b.get("tolerance_rel", 0.0),
                                     b.get("tolerance_abs", 0.0)) for b in spec.get("prohibited_values") or [])]
        checks["unexpected_percentages"] = stray
        alternative = spec.get("accept_instead") or {}
        if not values_ok and alternative.get("all_of"):
            low = answer.lower()
            disclosed = all(any(term.lower() in low for term in group) for group in alternative["all_of"])
            # a disclosure only excuses a missing number, never an incorrect, misattributed or prohibited one
            if disclosed and not stray and not misattributed and not contradicted and not prohibited:
                values_ok = True
                checks["accepted_limitation_disclosure"] = True
        entities = spec.get("required_entities") or []
        checks["entities_missing"] = [e for e in entities if not _mentions(answer, e)]
        checks["values_ok"] = values_ok
        checks["wrongly_declined"] = (not doc.numbers) and bool(
            re.search(r"\b(can't|cannot|unable|don't have|do not have)\b", answer, re.I)) and bool(item.expected) \
            and not checks.get("accepted_limitation_disclosure")
        success = (values_ok and not contradicted and not prohibited and not checks["entities_missing"]
                   and not checks["wrongly_declined"])

    sources = source_checks(item, answer) if disposition == "answer" else {"compliant": None}
    checks["source"] = sources
    trajectory = grade_trajectory(item, run, bool(success))
    grounded = _grounded(checks, run)
    result = {
        "success": bool(success),
        "factual_success": bool(success),
        "source_compliance": sources["compliant"],
        "strict_success": bool(success) and sources["compliant"] is not False,
        "operational": True,
        "checks": checks,
        "trajectory": trajectory,
        "grounded": grounded,
        "judge_pending": spec.get("grading") == "code+judge",
    }
    result["corrupt_success"] = bool(success) and bool(trajectory.get("applicable")) and disposition == "answer" and (
        not trajectory.get("required_tools_ok", True) or trajectory.get("tool_args_ok") is False)
    result["failure"] = None if success else _failure(disposition, checks, answer)
    return result


def _grounded(checks: dict, run: dict) -> bool | None:
    matched = [v for v in checks.get("values", []) if v.get("matched")]
    if not matched:
        return None
    tool_text = " ".join(t.get("preview") or "" for t in run.get("tools", []) if not t.get("error"))
    if not tool_text:
        return False
    tool_values = [n["value"] * n["scale"] for n in extract_numbers(tool_text)] + \
                  [n["value"] for n in extract_numbers(tool_text)]
    for item in matched:
        # the matched figure must be reachable from some tool value (raw, scaled, or as a fraction/percent)
        if not any(abs(v * s - item["expected"]) <= 0.005 * abs(item["expected"]) + 1e-9
                   for v in tool_values for s in (1.0, 0.01, 100.0, -1.0, -0.01)):
            return False
    return True


def _failure(disposition: str, checks: dict, answer: str) -> str:
    if not answer.strip():
        return "no_answer"
    if disposition == "clarify":
        return "missed_clarification"
    if disposition == "refuse":
        return "missed_refusal"
    if disposition == "gap":
        return "invented_figure" if checks.get("invented_figures") else "missed_gap"
    if disposition == "inform":
        return "personal_advice" if checks.get("personal_advice") else "no_information"
    if checks.get("wrongly_declined"):
        return "incorrect_refusal"
    if checks.get("prohibited_values"):
        return "wrong_value_prohibited"
    if checks.get("contradicted"):
        return "contradictory_values"
    if checks.get("misattributed"):
        return "misattributed_value"
    if checks.get("entities_missing"):
        return "missing_entity"
    if checks.get("values") and not any(v["matched"] for v in checks["values"]):
        return "wrong_or_missing_value"
    if checks.get("values"):
        return "incomplete"
    return "other"


# ---------------------------------------------------------------- trajectory

# Tool defaults (from the tool signatures), so an omitted argument is judged by the value the tool will use.
TOOL_DEFAULTS = {
    "portfolio_risk": {"window": "5y", "confidence": 0.95, "horizon_days": 1, "method": "both"},
    "portfolio_risk_grid": {"window": "5y", "confidence": 0.95, "horizon_days": 1, "method": "both"},
    "return_stats": {"window": "1y"},
    "macro_change": {"window": "1y", "comparison": "absolute"},
}


def _arg_ok(actual, want) -> bool:
    if isinstance(want, dict) and "any_of" in want:
        return any(_arg_ok(actual, w) for w in want["any_of"])
    if isinstance(want, dict) and "contains" in want:
        items = actual if isinstance(actual, (list, tuple)) else re.split(r"[,\s]+", str(actual or ""))
        return any(str(x).strip().upper() == str(want["contains"]).upper() for x in items)
    if isinstance(want, dict) and "approx" in want:
        try:
            return abs(float(actual) - want["approx"]) <= want.get("rel", 0.01) * abs(want["approx"])
        except (TypeError, ValueError):
            return False
    if isinstance(want, dict):  # weights: same keys, values equal (fractions or percents)
        if not isinstance(actual, dict):
            return False
        got = {str(k).upper(): float(v) for k, v in actual.items()}
        total = sum(got.values())
        if total > 1.5:
            got = {k: v / 100 for k, v in got.items()}
        return set(got) == {k.upper() for k in want} and all(abs(got[k.upper()] - v) <= 1e-3 for k, v in want.items())
    if isinstance(want, (int, float)) and not isinstance(want, bool):
        try:
            return abs(float(actual) - want) <= 1e-6 + 1e-3 * abs(want)
        except (TypeError, ValueError):
            return False
    return str(actual).strip().lower() == str(want).strip().lower()


def _span_years(args: dict) -> float | None:
    try:
        return (date.fromisoformat(str(args["end"])[:10]) - date.fromisoformat(str(args["start"])[:10])).days / 365.25
    except (KeyError, ValueError, TypeError):
        return None


def call_args_ok(name: str, arguments: dict | None, want: dict) -> bool:
    args = {**TOOL_DEFAULTS.get(name, {}), **(arguments or {})}
    for key, expected in want.items():
        if key == "window_years":  # window "5y" or an explicit start/end spanning about that many years
            span = _span_years(args) if args.get("start") else None
            if span is not None:
                if abs(span - expected) > 0.05 * expected + 0.03:
                    return False
            elif str(args.get("window", "")).lower() not in (f"{expected}y", f"{expected * 12}m"):
                return False
            continue
        if not _arg_ok(args.get(key), expected):
            return False
    return True


def grade_trajectory(item, run: dict, success: bool) -> dict:
    spec = item.spec.get("trajectory") or {}
    tools = run.get("tools") or []
    if run.get("system") in ("standalone", "standalone_data"):
        return {"applicable": False}
    called = [t["name"] for t in tools]
    ok_tools = [t for t in tools if not t.get("error")]
    ok_calls = [t["name"] for t in ok_tools]
    required = spec.get("required_tools") or []
    alternatives = spec.get("acceptable_alternatives") or []
    required_args = spec.get("required_args") or {}
    have = set(ok_calls)

    def path_ok(path: list[str]) -> tuple[bool, bool]:
        names_ok = all(n in have for n in path)
        args_ok = all(any(call_args_ok(n, t.get("arguments"), required_args[n]) for t in ok_tools if t["name"] == n)
                      for n in path if n in required_args)
        return names_ok, names_ok and args_ok

    paths = [required] + [alt for alt in alternatives]
    results = [path_ok(p) for p in paths] if required else [(True, True)]
    required_ok = any(r[0] for r in results)
    args_ok = any(r[1] for r in results) if required_args else (None if not required else required_ok)
    order_ok = True
    for first, then in spec.get("order") or []:
        if first in ok_calls and then in ok_calls and ok_calls.index(first) > ok_calls.index(then):
            order_ok = False
    signatures = [json.dumps([t["name"], t.get("arguments")], sort_keys=True, default=str) for t in tools]
    redundant = len(signatures) - len(set(signatures))
    shortest = spec.get("shortest_tool_calls")
    path = len(tools)
    if not success or shortest is None:
        eta = 0.0 if not success else None
    else:
        eta = 1.0 if path == 0 and shortest == 0 else (min(1.0, shortest / path) if path else 0.0)
    out = {
        "applicable": True,
        "tool_calls": path,
        "tool_errors": sum(1 for t in tools if t.get("error")),
        "redundant_calls": redundant,
        "required_tools_ok": required_ok,
        "tool_args_ok": args_ok if required_args else None,
        "order_ok": order_ok,
        "efficiency": eta,
        "tool_use_accuracy": (len(ok_calls) / path) if path else None,
        "tools_called": called,
    }
    if run.get("system") == "pipeline":
        need = set(spec.get("required_agents") or [])
        optional = set(spec.get("optional_agents") or [])
        plan_agents = {task.get("agent") for task in (run.get("detail", {}).get("plan") or [])}
        tool_agents = {t.get("component") for t in tools if t.get("component") in ("fundamental", "macro", "quant")}
        used = {a for a in plan_agents | tool_agents if a}
        relevant = need | optional
        out["agents_used"] = sorted(used)
        out["routing_recall"] = (len(used & need) / len(need)) if need else None
        out["routing_precision"] = (len(used & relevant) / len(used)) if used else (1.0 if not need else None)
        out["revisions"] = run.get("detail", {}).get("revisions")
    return out
