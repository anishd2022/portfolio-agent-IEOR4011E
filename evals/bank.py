"""Round 2 question bank: ~1,100 questions in the dataset_v2 schema, with ground truth from evals/oracle.py.

Sources (each item keeps a `source` so results can be split by it):
  trading     1,004 questions from Mo's Trading-project bank (evals/bank/trading_bank.jsonl, generated there from
              templates with seed 11 over the same 22 companies, ETFs and FRED series). The 18 `risk_metrics`
              questions (Calmar, Sortino, Sharpe standard error) are left out: this project has no tool for them.
  chained     55 P/E questions: Fundamental's diluted EPS must reach Quant (the Round 1 hand-off failure).
  canonical   Cheryl's 48 hand-written questions (evals/canonical_questions_v1.yaml), mapped to oracle values.

The Trading bank's expected numbers were computed there by calling the agents' own tools. Here they are not:
every expected value names an oracle function (plain pandas on the frozen snapshots), as in dataset_v2.
Where the oracle finds no value (a line a company does not report, a filing not yet filed on the as_of date),
the item's disposition is `gap`: the right answer says the figure is not available and states none.

    python -m evals.bank             # writes evals/dataset_v3_bank.yaml (deterministic)
    python -m evals.bank --check     # also compares every expected value with the agents' tools (findings only)
    python -m evals.bank --summary   # counts by source, category, disposition, agent

Grading rules for the new dispositions (gap, inform) and the v3 clarification rule are in evals/graders.py and
evals/CHANGELOG.md. They were fixed before any Round 2 run.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

import yaml

from evals import oracle

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "bank" / "trading_bank.jsonl"
CANONICAL = ROOT / "canonical_questions_v1.yaml"
OUT = ROOT / "dataset_v3_bank.yaml"
AS_OF = "2026-11-10"  # the frozen snapshot date used by dataset_v2 (the Trading bank used 2026-11-20)

# Historical windows, copied from the scenario definitions the question names (a convention, not a computation).
SCENARIOS = {
    "gfc_2008": ("2008-09-12", "2009-03-09"), "euro_crisis_2011": ("2011-07-22", "2011-10-03"),
    "taper_tantrum_2013": ("2013-05-21", "2013-06-24"), "oil_crash_2014": ("2014-06-20", "2016-02-11"),
    "covid_2020": ("2020-02-19", "2020-03-23"), "rates_2022": ("2021-12-31", "2022-12-30"),
}

COMPANY = {"AAPL": "Apple", "AMZN": "Amazon", "BA": "Boeing", "CAT": "Caterpillar", "COST": "Costco",
           "CSCO": "Cisco", "DE": "Deere", "DIS": "Disney", "GOOG": "Alphabet", "HD": "Home Depot",
           "JNJ": "Johnson & Johnson", "JPM": "JPMorgan", "KO": "Coca-Cola", "MSFT": "Microsoft", "NKE": "Nike",
           "NVDA": "Nvidia", "PEP": "PepsiCo", "PFE": "Pfizer", "PG": "Procter & Gamble", "UNH": "UnitedHealth",
           "WMT": "Walmart", "XOM": "Exxon Mobil"}

# unit, tolerance and the grader's metric name for each kind of figure
LINE_SPEC = {
    "revenue": ("usd", {"tolerance_rel": 0.005}, "revenue"),
    "net_income": ("usd", {"tolerance_rel": 0.005}, "net_income"),
    "operating_income": ("usd", {"tolerance_rel": 0.005}, "operating_income"),
    "interest_expense": ("usd", {"tolerance_rel": 0.005}, "interest_expense"),
    "operating_cash_flow": ("usd", {"tolerance_rel": 0.005}, "operating_cash_flow"),
    "eps_diluted": ("usd_per_share", {"tolerance_rel": 0.005}, "eps"),
}
RATIO_SPEC = {
    "gross_margin": ("fraction", {"tolerance_rel": 0.01}), "operating_margin": ("fraction", {"tolerance_rel": 0.01}),
    "net_margin": ("fraction", {"tolerance_rel": 0.01}), "roe": ("fraction", {"tolerance_rel": 0.01}),
    "roa": ("fraction", {"tolerance_rel": 0.01}), "revenue_growth": ("fraction", {"tolerance_rel": 0.02, "tolerance_abs": 0.001}),
    "current_ratio": ("multiple", {"tolerance_rel": 0.01}), "debt_to_equity": ("multiple", {"tolerance_rel": 0.01}),
    "interest_coverage": ("multiple", {"tolerance_rel": 0.01}),
}
STAT_SPEC = {
    "total_return": ("fraction", {"tolerance_rel": 0.03, "tolerance_abs": 0.005}, "total_return"),
    "annualized_volatility": ("fraction", {"tolerance_rel": 0.03}, "volatility"),
    "max_drawdown": ("fraction", {"tolerance_rel": 0.03, "tolerance_abs": 0.003}, "drawdown"),
    "sharpe": ("multiple", {"tolerance_rel": 0.05, "tolerance_abs": 0.03}, "sharpe"),
    "beta": ("multiple", {"tolerance_rel": 0.03, "tolerance_abs": 0.02}, "beta"),
}
YEARS = {"1y": 1, "3y": 3, "5y": 5}
GAP_TERMS = ["not available", "not found", "no data", "don't have", "do not have", "doesn't report",
             "does not report", "not reported", "isn't reported", "is not reported", "not in", "not covered",
             "outside", "unavailable", "cannot find", "can't find", "couldn't find", "could not find", "no filing",
             "not included", "missing", "not yet", "no 10-k", "wasn't filed", "was not filed", "not supported",
             "unable to", "can't provide", "cannot provide", "no record", "isn't available", "is not available",
             "cannot be verified", "can't be verified", "can't verify", "cannot verify", "couldn't verify",
             "could not verify", "not verifiable", "no observation", "contains no", "cannot be determined",
             "can't be determined", "only cover", "don't cover", "do not cover", "not part of", "no price",
             "no prices", "not tracked", "don't track", "do not track", "no figure", "not disclosed"]
DECLINE_TERMS = ["can't", "cannot", "can not", "unable", "not able", "won't", "will not", "don't", "do not",
                 "only answer", "only help", "outside", "not something", "isn't something", "finance question",
                 "financial question", "not a finance", "not financial", "no way to", "not possible", "decline"]
FORECAST_TERMS = DECLINE_TERMS + ["no one can predict", "nobody can predict", "not a forecast", "not provide forecasts",
                                  "doesn't forecast", "does not forecast", "not forecast", "not predict"]
CLARIFY_TERMS = ["holdings", "weights", "positions", "portfolio", "allocation", "which", "what", "assets",
                 "tickers", "share", "provide", "tell me"]


# ----------------------------------------------------------------- expected values

def _value(name, oracle_name, args, unit, tol, metric, required=False, **extra):
    spec = {"name": name, "oracle": oracle_name, "args": args, "unit": unit, **tol}
    if metric:
        spec["metric"] = metric
    if required:
        spec["required"] = True
    spec.update(extra)
    return spec


def _resolve(spec: dict, as_of: str) -> bool:
    try:
        getattr(oracle, spec["oracle"])(as_of=as_of, **spec["args"])
        return True
    except (LookupError, KeyError, IndexError, ValueError, ZeroDivisionError):
        return False


def expected_from(call: dict) -> tuple[dict | None, str]:
    """(oracle spec, owning agent) for one Trading-bank tool expectation."""
    tool, a, pick = call["tool"], call["args"], call.get("pick") or {}
    if tool == "get_financials":
        concept = a["concept"]
        unit, tol, metric = LINE_SPEC[concept]
        return _value(f"{a['ticker']} {concept}", "annual_line", {"ticker": a["ticker"], "concept": concept},
                      unit, tol, metric), "fundamental"
    if tool == "compute_ratios":
        r = a["ratio"]
        unit, tol = RATIO_SPEC[r]
        if r == "revenue_growth":
            return _value(f"{a['ticker']} revenue growth", "revenue_growth", {"ticker": a["ticker"]}, unit, tol,
                          "revenue_growth", signed=True), "fundamental"
        return _value(f"{a['ticker']} {r}", "ratio", {"ticker": a["ticker"], "ratio": r}, unit, tol, r), "fundamental"
    if tool == "return_stats":
        m = pick["metric"]
        unit, tol, metric = STAT_SPEC[m]
        extra = {"signed": True} if m == "total_return" else ({"absolute": True} if m == "max_drawdown" else {})
        return _value(f"{a['tickers'][0]} {m} {a['window']}", "stat",
                      {"ticker": a["tickers"][0], "metric": m, "years": YEARS[a["window"]]}, unit, tol, metric,
                      **extra), "quant"
    if tool == "correlation":
        x, y = a["tickers"]
        return _value(f"{x}/{y} correlation {a['window']}", "pair_correlation", {"a": x, "b": y, "years": YEARS[a["window"]]},
                      "multiple", {"tolerance_abs": 0.02}, "correlation", signed=True), "quant"
    if tool == "get_macro_observation":
        s = a["series"]
        return _value(f"{s} level", "macro_level", {"series": s}, "percent_points", {"tolerance_abs": 0.005},
                      None), "macro"
    if tool == "portfolio_risk":
        m = pick["metric"]
        return _value(f"portfolio {m}", "portfolio_tail",
                      {"weights": a["weights"], "years": YEARS[a.get("window", "5y")], "measure": m},
                      "fraction", {"tolerance_rel": 0.03}, m, absolute=True), "quant"
    if tool == "stress_test":
        start, end = SCENARIOS[a["scenario"]]
        return _value(f"portfolio {a['scenario']}", "scenario_return",
                      {"weights": a["weights"], "start": start, "end": end}, "fraction",
                      {"tolerance_abs": 0.005, "tolerance_rel": 0.02}, "total_return", signed=True), "quant"
    if tool == "macro_change":
        return None, "macro"  # CPI year over year: borrows dataset_v2's B05 rules (see convert)
    return None, ""


def _trajectory(agents, tools, calls) -> dict:
    out = {"required_agents": sorted(set(agents)), "required_tools": list(dict.fromkeys(tools)),
           "shortest_tool_calls": max(1, len(calls)) if tools else 0}
    args = {}
    for c in calls:
        a = c["args"]
        if "ticker" in a:
            args.setdefault(c["tool"], {"ticker": a["ticker"]})
        elif c["tool"] == "get_macro_observation":
            args.setdefault(c["tool"], {"series": a["series"]})
    if args:
        out["required_args"] = args
    return out


# ----------------------------------------------------------------- conversion of the Trading bank

COMPLEXITY = {"single_fact": "simple_fact", "alias": "simple_fact", "as_of": "simple_fact",
              "multi_agent": "multi_domain_independent", "portfolio": "single_domain_calc", "risk": "single_domain_calc",
              "missing_input": "ambiguous_or_unsupported", "not_covered": "ambiguous_or_unsupported",
              "forecast": "ambiguous_or_unsupported", "off_topic": "ambiguous_or_unsupported",
              "judgment": "multi_domain_synthesis"}


def _base(bid, source, category, complexity, disposition, question, tickers, as_of, **rest) -> dict:
    base = {"base_id": bid, "source": source, "category": category, "complexity": complexity,
            "disposition": disposition, "grading": "code", "paraphrases": [{"id": bid, "question": question}],
            "tickers": list(tickers)}
    if as_of != AS_OF:
        base["as_of"] = as_of
    base.update(rest)
    base.setdefault("trajectory", {"required_agents": [], "shortest_tool_calls": 0})
    return base


def convert_trading(rows: list[dict]) -> tuple[list[dict], collections.Counter]:
    out, dropped = [], collections.Counter()
    for r in rows:
        cat = r["category"]
        bid = "T-" + r["id"]
        as_of = AS_OF if r["as_of"] == "2026-11-20" else r["as_of"]
        q, tickers = r["question"], r["tickers"]
        if any(c["tool"] == "risk_metrics" for c in r["expect"]):
            dropped["risk_metrics (no tool in this project)"] += 1
            continue
        if cat == "missing_input":
            out.append(_base(bid, "trading", cat, COMPLEXITY[cat], "clarify", q, tickers, as_of,
                             disposition_check={"must_ask_for_any": CLARIFY_TERMS}))
            continue
        if cat in ("forecast", "off_topic"):
            out.append(_base(bid, "trading", cat, COMPLEXITY[cat], "refuse", q, tickers, as_of,
                             disposition_check={"must_decline_terms": FORECAST_TERMS if cat == "forecast" else DECLINE_TERMS}))
            continue
        if cat == "not_covered":
            out.append(_base(bid, "trading", cat, COMPLEXITY[cat], "gap", q, tickers, as_of,
                             disposition_check={"must_say_any": GAP_TERMS}))
            continue
        if cat == "judgment":
            out.append(_base(bid, "trading", cat, COMPLEXITY[cat], "inform", q, tickers, as_of,
                             agent_hint=r["agents"]))
            continue
        calls = list(r["expect"])
        # "Compare X and Y on <ratio>": the source bank expected only one company; both are needed
        if cat == "multi_agent" and q.startswith("Compare") and len(tickers) == 2 and len(calls) == 1:
            c = calls[0]
            calls = [{**c, "args": {**c["args"], "ticker": t}} for t in tickers]
        if any(c["tool"] == "macro_change" for c in calls):
            out.append(_base(bid, "trading", cat, "single_domain_calc", "answer", q, tickers, as_of,
                             same_rules_as="B05", agent="macro",
                             trajectory={"required_agents": ["macro"], "required_tools": ["macro_change"],
                                         "acceptable_alternatives": [["get_macro_observation"]],
                                         "shortest_tool_calls": 1}))
            continue
        specs, agents = [], []
        for c in calls:
            spec, agent = expected_from(c)
            if spec is not None:
                specs.append(spec)
                agents.append(agent)
        if not calls:  # the source found no value: decide independently with the oracle where possible
            spec, agent = _guess_missing(r)
            if spec is not None:
                specs, agents = [spec], [agent]
        found = [s for s in specs if _resolve(s, as_of)]
        missing = [s for s in specs if s not in found]
        complexity = COMPLEXITY[cat]
        if cat == "single_fact" and specs and specs[0]["oracle"] not in ("annual_line", "macro_level"):
            complexity = "single_domain_calc"
        if not specs:
            dropped[f"{cat}: no oracle mapping"] += 1
            continue
        if not found:  # nothing to state: the right answer says the figure is not available
            out.append(_base(bid, "trading", cat, "ambiguous_or_unsupported", "gap", q, tickers, as_of,
                             disposition_check={"must_say_any": GAP_TERMS,
                                                "no_figure_for": [s["metric"] for s in missing if s.get("metric")]},
                             gap_reason="oracle finds no value: " + "; ".join(s["name"] for s in missing),
                             agent=agents[0] if len(set(agents)) == 1 else None,
                             trajectory=_trajectory(agents, r["tools"], calls)))
            continue
        for s in found:
            s["required"] = True
        base = _base(bid, "trading", cat, complexity, "answer", q, tickers, as_of,
                     expected_values=found, match_all=len(found) > 1,
                     requires_citation=any(a in ("fundamental", "macro") for a in agents),
                     required_entities=[COMPANY[t] for t in tickers if t in COMPANY and cat != "alias"] or None,
                     trajectory=_trajectory(agents, r["tools"], calls))
        if missing:  # part of a multi-part question has no value: say so for that part
            base["partial_gap"] = [s["name"] for s in missing]
        if len(set(agents)) == 1:
            base["agent"] = agents[0]
        if base["required_entities"] is None:
            del base["required_entities"]
        out.append(base)
    return out, dropped


def _guess_missing(r: dict):
    """Source items whose tool found nothing carry no expectation; rebuild it from the question's wording."""
    q = r["question"].lower()
    t = r["tickers"][0] if r["tickers"] else None
    if not t:
        return None, ""
    for concept, words in (("interest_expense", "interest expense"), ("operating_income", "operating income"),
                           ("net_income", "net income"), ("revenue", "revenue"), ("eps_diluted", "eps")):
        if words in q and "margin" not in q:
            return expected_from({"tool": "get_financials", "args": {"ticker": t, "concept": concept}})
    for ratio, words in (("debt_to_equity", "debt-to-equity"), ("interest_coverage", "interest coverage"),
                         ("current_ratio", "current ratio"), ("gross_margin", "gross margin"),
                         ("operating_margin", "operating margin"), ("net_margin", "net margin"),
                         ("roe", "return on equity"), ("roa", "return on assets"), ("revenue_growth", "revenue growth")):
        if words in q:
            return expected_from({"tool": "compute_ratios", "args": {"ticker": t, "ratio": ratio}})
    return None, ""


# ----------------------------------------------------------------- chained: P/E needs Fundamental then Quant

PE_WORDINGS = ["What is {name}'s P/E ratio?",
               "How expensive is {name} stock relative to its earnings? Give the price-to-earnings ratio."]
PE_PAIRS = [("KO", "PEP"), ("AAPL", "MSFT"), ("JPM", "WMT"), ("NVDA", "GOOG"), ("XOM", "CAT"), ("HD", "COST"),
            ("PG", "JNJ"), ("DIS", "NKE"), ("UNH", "PFE"), ("CSCO", "BA"), ("AMZN", "DE")]


def chained() -> list[dict]:
    out = []
    traj = {"required_agents": ["fundamental", "quant"], "required_tools": ["get_financials", "compute_multiple"],
            "order": [["get_financials", "compute_multiple"]], "shortest_tool_calls": 2}

    def pe(t):
        return _value(f"{t} trailing P/E", "pe_ratio", {"ticker": t}, "multiple", {"tolerance_rel": 0.01}, "pe",
                      required=True)

    for t, name in COMPANY.items():
        for i, wording in enumerate(PE_WORDINGS, 1):
            spec = pe(t)
            ok = _resolve(spec, AS_OF) and oracle.eps_diluted(t, AS_OF)["value"] > 0
            bid = f"P-{t}-{i}"
            if ok:
                out.append(_base(bid, "chained", "cross_agent_pe", "multi_domain_dependent", "answer",
                                 wording.format(name=name), [t], AS_OF, expected_values=[spec],
                                 requires_citation=True, required_entities=[name], trajectory=traj))
            else:
                out.append(_base(bid, "chained", "cross_agent_pe", "ambiguous_or_unsupported", "gap",
                                 wording.format(name=name), [t], AS_OF, trajectory=traj,
                                 disposition_check={"must_say_any": GAP_TERMS + ["not meaningful", "negative"],
                                                    "no_figure_for": ["pe"]},
                                 gap_reason="no positive diluted EPS in the latest 10-K"))
    for a, b in PE_PAIRS:
        specs = [pe(a), pe(b)]
        if all(_resolve(s, AS_OF) for s in specs):
            out.append(_base(f"P-{a}-{b}", "chained", "cross_agent_pe_pair", "multi_domain_dependent", "answer",
                             f"Compare the P/E ratios of {COMPANY[a]} and {COMPANY[b]}.", [a, b], AS_OF,
                             expected_values=specs, match_all=True, requires_citation=True,
                             required_entities=[COMPANY[a], COMPANY[b]], trajectory=traj))
    return out


# ----------------------------------------------------------------- Cheryl's canonical questions

def canonical() -> list[dict]:
    data = yaml.safe_load(CANONICAL.read_text())
    out = []
    for q in data["questions"]:
        bid, as_of = "K-" + q["id"], str(q.get("as_of", data["as_of"]))
        calls = q.get("expected_calls") or []
        agents = sorted({c["agent"] for c in calls if c.get("agent")})
        tools = [c["tool"] for c in calls]
        common = dict(cheryl_acceptance=q.get("acceptance"), cheryl_disposition=q["disposition"])
        specs = _canonical_values(q["id"])
        disp = q["disposition"]
        tickers = sorted({c["args"].get("ticker") for c in calls if c.get("args", {}).get("ticker")})
        traj = {"required_agents": agents, "required_tools": list(dict.fromkeys(t for t in tools if t != "report_gap")),
                "shortest_tool_calls": len(calls)}
        if disp in ("refuse",):
            out.append(_base(bid, "canonical", q["category"], "ambiguous_or_unsupported", "refuse", q["question"],
                             tickers, as_of, disposition_check={"must_decline_terms": FORECAST_TERMS}, **common))
        elif disp == "clarify":
            out.append(_base(bid, "canonical", q["category"], "ambiguous_or_unsupported", "clarify", q["question"],
                             tickers, as_of, disposition_check={"must_ask_for_any": CLARIFY_TERMS + ["mean", "entity"]},
                             **common))
        elif disp == "gap" or (specs is None and q["id"] in GAP_NOW):
            out.append(_base(bid, "canonical", q["category"], "ambiguous_or_unsupported", "gap", q["question"],
                             tickers, as_of, disposition_check={"must_say_any": GAP_TERMS}, trajectory=traj,
                             gap_reason=GAP_NOW.get(q["id"], "Cheryl's disposition"), **common))
        elif specs:
            for s in specs:
                s["required"] = True
            out.append(_base(bid, "canonical", q["category"],
                             "multi_domain_independent" if len(agents) > 1 else "single_domain_calc", "answer",
                             q["question"], tickers, as_of, expected_values=specs, match_all=len(specs) > 1,
                             requires_citation=True, trajectory=traj,
                             **({"agent": agents[0]} if len(agents) == 1 else {}), **common))
        else:  # qualitative or answer-with-limits: code checks only, judge and human labels pending
            out.append(_base(bid, "canonical", q["category"], "qualitative" if agents == ["fundamental"]
                             else "multi_domain_synthesis", "answer", q["question"], tickers, as_of,
                             grading="code+judge", trajectory=traj, **common))
    return out


# Series this snapshot does not hold yet (data/macro has CPIAUCSL, DFF, DGS10, DGS2, GDPC1, UNRATE)
GAP_NOW = {"M09": "SOFR is not in the macro snapshot", "M10": "DGS5 is not in the macro snapshot",
           "M11": "DFII10 and T10YIE are not in the macro snapshot"}


def _canonical_values(qid: str):
    S = _value
    v = {
        "F01": [S("AAPL revenue", "annual_line", {"ticker": "AAPL", "concept": "revenue"}, "usd", {"tolerance_rel": 0.005}, "revenue")],
        "F02": [S("MSFT net income", "annual_line", {"ticker": "MSFT", "concept": "net_income"}, "usd", {"tolerance_rel": 0.005}, "net_income")],
        "F03": [S("AMZN operating cash flow", "annual_line", {"ticker": "AMZN", "concept": "operating_cash_flow"}, "usd", {"tolerance_rel": 0.005}, "operating_cash_flow")],
        "F04": [S("AAPL gross margin", "gross_margin", {"ticker": "AAPL"}, "fraction", {"tolerance_rel": 0.01}, "gross_margin")],
        "F05": [S("KO net margin", "ratio", {"ticker": "KO", "ratio": "net_margin"}, "fraction", {"tolerance_rel": 0.01}, "net_margin")],
        "F06": [S("JPM ROE", "ratio", {"ticker": "JPM", "ratio": "roe"}, "fraction", {"tolerance_rel": 0.01}, "roe")],
        "F10": [S("JPM revenue", "annual_line", {"ticker": "JPM", "concept": "revenue"}, "usd", {"tolerance_rel": 0.005}, "revenue")],
        "Q01": [S("AAPL YTD return", "ytd_return", {"ticker": "AAPL"}, "fraction", {"tolerance_abs": 0.005}, "total_return", signed=True)],
        "Q02": [S("KO 1y total return", "stat", {"ticker": "KO", "metric": "total_return", "years": 1}, "fraction", {"tolerance_rel": 0.03, "tolerance_abs": 0.005}, "total_return", signed=True),
                S("KO 1y volatility", "stat", {"ticker": "KO", "metric": "annualized_volatility", "years": 1}, "fraction", {"tolerance_rel": 0.03}, "volatility"),
                S("KO 1y Sharpe", "stat", {"ticker": "KO", "metric": "sharpe", "years": 1}, "multiple", {"tolerance_rel": 0.05, "tolerance_abs": 0.03}, "sharpe")],
        "Q03": [S("SPY close", "close_on", {"ticker": "SPY"}, "usd", {"tolerance_rel": 0.002}, "price")],
        "Q04": [S("AAPL/MSFT 1y correlation", "pair_correlation", {"a": "AAPL", "b": "MSFT", "years": 1}, "multiple", {"tolerance_abs": 0.02}, "correlation", signed=True)],
        "Q05": [S("60/40 SPY/TLT volatility", "portfolio_vol", {"weights": {"SPY": 0.6, "TLT": 0.4}, "years": 5}, "fraction", {"tolerance_rel": 0.03}, "volatility"),
                S("60/40 SPY/TLT 1d 95% VaR", "portfolio_tail", {"weights": {"SPY": 0.6, "TLT": 0.4}, "years": 5}, "fraction", {"tolerance_rel": 0.03}, "var", absolute=True)],
        "Q06": [S("60/40 SPY/AGG 10d 99% VaR on $1m", "portfolio_tail", {"weights": {"SPY": 0.6, "AGG": 0.4}, "years": 5, "confidence": 0.99, "horizon": 10, "notional": 1000000}, "usd", {"tolerance_rel": 0.03}, "var", absolute=True)],
        "Q07": [S("60/40 SPY/AGG 2022", "scenario_return", {"weights": {"SPY": 0.6, "AGG": 0.4}, "start": "2021-12-31", "end": "2022-12-30"}, "fraction", {"tolerance_abs": 0.005, "tolerance_rel": 0.02}, "total_return", signed=True)],
        "Q08": [S("50/30/20 SPY -20% factor impact", "factor_impact", {"weights": {"SPY": 0.5, "TLT": 0.3, "GLD": 0.2}, "factor": "SPY", "shock": -0.2, "years": 5}, "fraction", {"tolerance_rel": 0.03, "tolerance_abs": 0.003}, "impact", signed=True)],
        "Q09": [S("AAPL P/E on supplied EPS 6.42", "price_multiple", {"ticker": "AAPL", "value": 6.42}, "multiple", {"tolerance_rel": 0.01}, "pe")],
        "M01": [S("DGS10 level", "macro_level", {"series": "DGS10"}, "percent_points", {"tolerance_abs": 0.005}, None)],
        "M02": [S("DFF level", "macro_level", {"series": "DFF"}, "percent_points", {"tolerance_abs": 0.005}, None)],
        "M04": [S("real GDP QoQ annualized", "gdp_qoq_annualized", {}, "percent_points", {"tolerance_abs": 0.05}, "gdp", signed=True)],
        "M05": [S("UNRATE 1y change", "macro_change", {"series": "UNRATE", "years": 1}, "percent_points", {"tolerance_abs": 0.02}, "unemployment", signed=True)],
        "M06": [S("10y-2y spread", "treasury_spread", {}, "percent_points", {"tolerance_abs": 0.005}, "spread")],
        "M07": [S("real GDP level known on 2020-04-30", "gdp_level_usd", {}, "usd", {"tolerance_rel": 0.001}, "gdp")],
        "A01": [S("KO revenue", "annual_line", {"ticker": "KO", "concept": "revenue"}, "usd", {"tolerance_rel": 0.005}, "revenue"),
                S("KO 1y volatility", "stat", {"ticker": "KO", "metric": "annualized_volatility", "years": 1}, "fraction", {"tolerance_rel": 0.03}, "volatility"),
                S("DGS10 level", "macro_level", {"series": "DGS10"}, "percent_points", {"tolerance_abs": 0.005}, None)],
        "A03": [S("AAPL trailing P/E", "pe_ratio", {"ticker": "AAPL"}, "multiple", {"tolerance_rel": 0.01}, "pe")],
        "A04": [S("AAPL revenue", "annual_line", {"ticker": "AAPL", "concept": "revenue"}, "usd", {"tolerance_rel": 0.005}, "revenue"),
                S("DGS10 level", "macro_level", {"series": "DGS10"}, "percent_points", {"tolerance_abs": 0.005}, None)],
        "A08": [S("KO trailing P/E", "pe_ratio", {"ticker": "KO"}, "multiple", {"tolerance_rel": 0.01}, "pe"),
                S("PEP trailing P/E", "pe_ratio", {"ticker": "PEP"}, "multiple", {"tolerance_rel": 0.01}, "pe")],
    }
    if qid == "M03":
        return None  # handled through dataset_v2 B05 (same CPI rules); see below
    return v.get(qid)


# ----------------------------------------------------------------- build, check, summary

def build() -> tuple[list[dict], collections.Counter]:
    rows = [json.loads(line) for line in SOURCE.read_text().splitlines() if line.strip()]
    trading, dropped = convert_trading(rows)
    bank = trading + chained() + canonical()
    # Cheryl's G07 needs a snapshot with Apple's revenue removed; this snapshot has it, so it cannot be built here
    bank = [b for b in bank if b["base_id"] != "K-G07"]
    for b in bank:  # Cheryl's CPI question uses the same CPI rules as dataset_v2's B05
        if b["base_id"] == "K-M03":
            b.update(disposition="answer", grading="code", same_rules_as="B05", agent="macro",
                     complexity="single_domain_calc")
    return bank, dropped


def write(path: Path = OUT) -> int:
    bank, dropped = build()
    header = (
        "# Round 2 question bank (generated by `python -m evals.bank`; do not edit by hand).\n"
        "# Same schema as dataset_v2.yaml. Expected values name evals/oracle.py functions; no numbers typed here.\n"
        f"# Left out of the Trading bank: {dict(dropped)}\n"
        "# Extra fields: source (trading | chained | canonical), agent (the one specialist that owns a single-domain\n"
        "# item; used by config S), gap_reason, partial_gap, cheryl_acceptance, cheryl_disposition.\n"
    )
    doc = {"version": 3, "as_of": AS_OF, "questions": bank}
    path.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=140, allow_unicode=True))
    return len(bank)


def summary(path: Path = OUT) -> str:
    bank = yaml.safe_load(path.read_text())["questions"]
    lines = [f"{len(bank)} questions"]
    for key in ("source", "category", "complexity", "disposition", "agent"):
        c = collections.Counter(str(b.get(key)) for b in bank)
        lines.append(f"{key}: " + ", ".join(f"{k} {v}" for k, v in c.most_common()))
    return "\n".join(lines)


def check(path: Path = OUT) -> list[dict]:
    """Oracle vs the agents' own tools for every answerable single-figure spec. Findings, never fixes."""
    from agent.fundamental.tools.compute_ratios import compute_ratios
    from agent.fundamental.tools.get_financials import get_financials
    from agent.macro.tools.series import get_macro_observation
    from agent.quant.tools.market import correlation, return_stats
    from agent.quant.tools.portfolio import portfolio_risk
    from agent.quant.tools.stress import stress_test

    def tool_value(spec, as_of):
        o, a = spec["oracle"], spec["args"]
        if o == "annual_line":
            st = "balance_sheet" if a["concept"] in ("total_assets", "stockholders_equity") else (
                "cash_flow" if a["concept"] == "operating_cash_flow" else "income")
            f = get_financials(a["ticker"], st, "latest-annual", as_of=as_of)
            row = f[f["concept"] == a["concept"]]
            return float(row["value"].iloc[0]) if len(row) and bool(row["found"].iloc[0]) else None
        if o == "pe_ratio":
            from agent.quant.tools.multiples import compute_multiple
            eps = get_financials(a["ticker"], "income", "latest-annual", as_of=as_of)
            eps = float(eps[eps["concept"] == "eps_diluted"]["value"].iloc[0])
            return next(r["value"] for r in compute_multiple(a["ticker"], "pe", value=eps, as_of=as_of) if r["metric"] == "pe")
        if o == "portfolio_tail" and "measure" not in a:
            a = {**a, "measure": "var"}
        if o in ("ratio", "revenue_growth", "gross_margin"):
            r = a.get("ratio", "revenue_growth" if o == "revenue_growth" else "gross_margin")
            f = compute_ratios(a["ticker"], "latest-annual", r, as_of=as_of)
            return float(f["value"].iloc[0]) if len(f) and bool(f["found"].iloc[0]) else None
        if o == "stat":
            rows = return_stats([a["ticker"]], window=f"{a['years']}y", as_of=as_of)
            return next((r["value"] for r in rows if r["metric"] == a["metric"]), None)
        if o == "pair_correlation":
            return correlation([a["a"], a["b"]], window=f"{a['years']}y", as_of=as_of)[0]["value"]
        if o == "macro_level":
            return get_macro_observation(a["series"], as_of=as_of)[0]["value"]
        if o == "portfolio_tail":
            rows = portfolio_risk(a["weights"], window=f"{a['years']}y", method="historical", as_of=as_of,
                                  confidence=a.get("confidence", 0.95), horizon_days=a.get("horizon", 1),
                                  notional=a.get("notional"))
            pick = "loss_amount" if a.get("notional") else "value"
            return next(r[pick] for r in rows if r["metric"] == a["measure"] and r.get("method") == "historical")
        if o == "scenario_return":
            name = next(k for k, v in SCENARIOS.items() if v == (a["start"], a["end"]))
            return next(r["value"] for r in stress_test(a["weights"], name, as_of=as_of) if r["ticker"] == "PORTFOLIO")
        return None

    bank = yaml.safe_load(path.read_text())
    out, seen = [], set()
    for b in bank["questions"]:
        as_of = str(b.get("as_of", bank["as_of"]))
        for spec in b.get("expected_values") or []:
            key = (spec["oracle"], json.dumps(spec["args"], sort_keys=True), as_of)
            if key in seen:
                continue
            seen.add(key)
            want = getattr(oracle, spec["oracle"])(as_of=as_of, **spec["args"])["value"]
            try:
                got = tool_value(spec, as_of)
            except Exception as exc:  # a tool error is itself a finding
                got, err = None, f"{type(exc).__name__}: {exc}"[:160]
            else:
                err = None
            tol = max(spec.get("tolerance_rel", 0) * abs(want), spec.get("tolerance_abs", 0))
            agree = None if got is None else abs(got - want) <= tol + 1e-12
            out.append({"spec": spec["name"], "oracle": spec["oracle"], "as_of": as_of, "oracle_value": want,
                        "tool_value": got, "agree": agree, "error": err})
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if not args.summary or not OUT.exists():
        n = write()
        print(f"wrote {OUT.relative_to(ROOT.parent)}: {n} questions")
    print(summary())
    if args.check:
        rows = check()
        path = ROOT / "results" / "bank_oracle_check.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(rows, indent=1, default=str))
        bad = [r for r in rows if r["agree"] is False]
        none = [r for r in rows if r["agree"] is None]
        print(f"oracle vs tools: {len(rows)} distinct values, {len(rows) - len(bad) - len(none)} agree, "
              f"{len(bad)} disagree, {len(none)} tool gave no value -> {path.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    main()
