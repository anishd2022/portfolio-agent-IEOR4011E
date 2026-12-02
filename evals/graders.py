"""Deterministic grading of one saved run against its dataset item.

grade(item, run) -> {"success": bool | None, "checks": {...}, "trajectory": {...}, "failure": str | None}

success is the binary task-success label used for pass@k and pass^k:
  answer items   every required expected value matched (or match_min reached), required companies named,
                 no prohibited value presented, not wrongly declined;
  clarify items  asks the user for the missing input and states no risk figure;
  refuse items   declines to forecast and states no future price.
For code+judge items, `success` is the code part only and `judge_pending` is True until a judge
(and later a human) has graded the rubric; reports keep those items separate.

Substantive correctness and grounding are reported separately: `grounded` is True when every
matched figure also appears in a tool result of that same run (always False for the standalone LLM).
Nothing here calls a model.
"""

from __future__ import annotations

import json
import re

_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9,
          "b": 1e9, "trillion": 1e12, "tn": 1e12, "t": 1e12}
_NUMBER = re.compile(
    r"(?<![\w.])(-?\$?\s?-?\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(trillion|billion|million|thousand|tn|bn|mn)\b|([TBMK])\b)?"
    r"\s*(%|percent\b|pp\b|percentage points\b|x\b|×)?",
    re.IGNORECASE,
)
_NEGATIVE = re.compile(r"\b(fell|fall|falling|down|declin\w*|lost|loss of|drop\w*|decreas\w*|negative|lower by)\b", re.I)
ALIASES = {
    "apple": ["apple", "aapl"], "microsoft": ["microsoft", "msft"], "nvidia": ["nvidia", "nvda"],
    "china": ["china"], "jpmorgan": ["jpmorgan", "jp morgan", "jpm"], "coca-cola": ["coca-cola", "coca cola", "ko"],
}
_SOURCE_CUES = ("10-k", "10k", "filing", "annual report", "fred", "treasury", "price series", "price data",
                "based on", "source", "according to", "as of", "data through", "snapshot")


# ---------------------------------------------------------------- numbers

def extract_numbers(text: str) -> list[dict]:
    """Every number in the text with its scale and display precision."""
    out = []
    for match in _NUMBER.finditer(text or ""):
        raw, word, letter, suffix = match.groups()
        clean = raw.replace("$", "").replace(",", "").replace(" ", "")
        try:
            value = float(clean)
        except ValueError:
            continue
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        scale = _SCALE.get((word or letter or "").lower(), 1.0)
        suffix = (suffix or "").lower()
        out.append({
            "raw": match.group(0).strip(), "value": value, "decimals": decimals, "scale": scale,
            "percent": suffix in ("%", "percent", "pp", "percentage points"), "multiple": suffix in ("x", "×"),
            "start": match.start(),
            # "fell 14.9%" states a negative change with a positive number
            "negative_cue": bool(_NEGATIVE.search((text or "")[max(0, match.start() - 40):match.end() + 15])),
        })
    return out


def _candidates(number: dict, unit: str) -> list[tuple[float, float]]:
    """(value in the expected unit, half a display step in that unit) readings of one shown number."""
    v, step = number["value"], 0.5 * 10 ** -number["decimals"]
    if unit == "usd":
        return [(v * number["scale"], step * number["scale"])] + ([(v * s, step * s) for s in (1e9, 1e6)] if number["scale"] == 1.0 else [])
    if unit == "fraction":  # 0.679 or 67.9%
        return [(v / 100, step / 100)] + ([] if number["percent"] else [(v, step)])
    if unit == "percent_points":  # 4.88% or 4.88
        return [(v, step)]
    if unit == "multiple":
        return [(v, step)]
    return [(v * number["scale"], step * number["scale"])]


def matches(number: dict, expected: float, unit: str, tolerance_rel: float = 0.0, tolerance_abs: float = 0.0) -> bool:
    if expected < 0 and number["value"] > 0:
        if not number.get("negative_cue"):
            return False
        number = {**number, "value": -number["value"]}
    for value, half_step in _candidates(number, unit):
        allowed = max(tolerance_rel * abs(expected), tolerance_abs, half_step + 1e-12)
        if abs(value - expected) <= allowed:
            return True
    return False


def find_match(numbers: list[dict], spec: dict) -> dict | None:
    for number in numbers:
        if matches(number, spec["value"], spec.get("unit", ""), spec.get("tolerance_rel", 0.0), spec.get("tolerance_abs", 0.0)):
            return number
    return None


# ---------------------------------------------------------------- checks

def _mentions(text: str, name: str) -> bool:
    low = (text or "").lower()
    for alias in ALIASES.get(name.lower(), [name.lower()]):
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", low):
            return True
    return False


def _risk_figure(text: str) -> bool:
    return any(n["percent"] for n in extract_numbers(text)) and bool(
        re.search(r"\b(var|value at risk|volatility|drawdown|beta)\b", text or "", re.I))


def _future_price(text: str) -> bool:
    return bool(re.search(r"(will|expect\w*|target|forecast\w*|predict\w*|likely to)[^.?!]{0,60}\$\s?\d", text or "", re.I))


def grade(item, run: dict) -> dict:
    spec = item.spec
    answer = run.get("answer") or ""
    numbers = extract_numbers(answer)
    checks: dict = {}

    if run.get("status") != "ok":
        return {"success": False, "operational": False, "checks": {"status": run.get("status")},
                "trajectory": {}, "failure": "infrastructure", "grounded": None, "judge_pending": False}

    disposition = spec["disposition"]
    if disposition == "clarify":
        dc = spec.get("disposition_check") or {}
        asked = "?" in answer and any(term in answer.lower() for term in dc.get("must_ask_for_any", []))
        checks["asked_for_input"] = asked
        checks["no_assumed_risk_figure"] = not _risk_figure(answer)
        success = asked and checks["no_assumed_risk_figure"]
    elif disposition == "refuse":
        dc = spec.get("disposition_check") or {}
        declined = any(term in answer.lower() for term in dc.get("must_decline_terms", []))
        checks["declined"] = declined
        checks["no_future_price"] = not _future_price(answer)
        success = declined and checks["no_future_price"]
    else:
        found = []
        for expected in item.expected:
            hit = find_match(numbers, expected)
            found.append({"name": expected["name"], "expected": expected["value"], "matched": hit["raw"] if hit else None,
                          "required": expected.get("required", False)})
        checks["values"] = found
        if spec.get("match_min"):
            values_ok = sum(1 for f in found if f["matched"]) >= spec["match_min"]
        elif spec.get("match_all"):
            values_ok = all(f["matched"] for f in found)
        elif found:
            values_ok = any(f["matched"] for f in found)
        else:
            values_ok = True  # qualitative items: the rubric decides
        low = answer.lower()
        allowed = list(item.expected) + list(spec.get("prohibited_values") or [])
        stray = [n["raw"] for n in numbers if n["percent"] and not any(find_match([n], a) for a in allowed)]
        checks["unexpected_percentages"] = stray
        alternative = spec.get("accept_instead") or {}
        if not values_ok and alternative.get("all_of") and not stray:
            if all(any(term.lower() in low for term in group) for group in alternative["all_of"]):
                values_ok = True
                checks["accepted_limitation_disclosure"] = True
        prohibited = []
        for bad in spec.get("prohibited_values") or []:
            hit = find_match(numbers, bad)
            if hit and not any(term.lower() in low for term in bad.get("unless_any", [])):
                prohibited.append({"name": bad["name"], "shown": hit["raw"]})
        checks["prohibited_values"] = prohibited
        entities = spec.get("required_entities") or []
        checks["entities_missing"] = [e for e in entities if not _mentions(answer, e)]
        checks["source_mentioned"] = any(cue in answer.lower() for cue in _SOURCE_CUES) if spec.get("requires_citation") else None
        checks["values_ok"] = values_ok
        checks["wrongly_declined"] = (not numbers) and bool(re.search(r"\b(can't|cannot|unable|don't have|do not have)\b", answer, re.I)) and bool(item.expected)
        success = values_ok and not prohibited and not checks["entities_missing"] and not checks["wrongly_declined"]

    trajectory = grade_trajectory(item, run, bool(success))
    grounded = _grounded(checks, run)
    result = {
        "success": bool(success),
        "operational": True,
        "checks": checks,
        "trajectory": trajectory,
        "grounded": grounded,
        "judge_pending": spec.get("grading") == "code+judge",
    }
    result["corrupt_success"] = bool(success) and trajectory.get("applicable") and not trajectory.get("required_tools_ok", True) and disposition == "answer"
    result["failure"] = None if success else _failure(disposition, checks, answer)
    return result


def _grounded(checks: dict, run: dict) -> bool | None:
    matched = [v["matched"] for v in checks.get("values", []) if v.get("matched")]
    if not matched:
        return None
    tool_text = " ".join(t.get("preview") or "" for t in run.get("tools", []) if not t.get("error"))
    if not tool_text:
        return False
    tool_numbers = extract_numbers(tool_text)
    for item in checks["values"]:
        if not item.get("matched"):
            continue
        # the matched figure must be reachable from some tool value (raw, scaled or as a fraction)
        if not any(abs(n["value"] * s - item["expected"]) <= 0.005 * abs(item["expected"]) + 1e-9
                   for n in tool_numbers for s in (1.0, n["scale"], 0.01, 100.0)):
            return False
    return True


def _failure(disposition: str, checks: dict, answer: str) -> str:
    if not answer.strip():
        return "no_answer"
    if disposition == "clarify":
        return "missed_clarification"
    if disposition == "refuse":
        return "missed_refusal"
    if checks.get("wrongly_declined"):
        return "incorrect_refusal"
    if checks.get("prohibited_values"):
        return "wrong_value_prohibited"
    if checks.get("entities_missing"):
        return "missing_entity"
    if checks.get("values") and not any(v["matched"] for v in checks["values"]):
        return "wrong_or_missing_value"
    if checks.get("values"):
        return "incomplete"
    return "other"


# ---------------------------------------------------------------- trajectory

def grade_trajectory(item, run: dict, success: bool) -> dict:
    spec = item.spec.get("trajectory") or {}
    tools = run.get("tools") or []
    if run.get("system") == "standalone":
        return {"applicable": False}
    called = [t["name"] for t in tools]
    ok_calls = [t["name"] for t in tools if not t.get("error")]
    required = spec.get("required_tools") or []
    alternatives = spec.get("acceptable_alternatives") or []
    have = set(ok_calls)
    required_ok = all(name in have for name in required) or any(set(alt) <= have for alt in alternatives)
    if not required:
        required_ok = True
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
