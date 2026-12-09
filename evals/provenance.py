"""Score 3: where each number in an answer comes from, and how many are unsupported.

    classify(answer, question, evidence, reference) -> {"numbers": [...], "counts": {...}, ...}

Every number the grader extracts from the answer (dates are already removed by evals/graders.py) gets one class,
checked in this order:

  contextual            a year, a small count or list number (an integer <= 12 with no unit), a window or horizon
                        ("5-year", "1-day"), a confidence level ("95% VaR"), an identifier ("FY25", "Q3", "10-K")
  user_provided         stated in the question (also 100 - x, so a 95% confidence gives its 5% tail)
  retrieved             equals, at the precision shown and in any of its unit readings, a value in this run's
                        evidence (tool returns for B and the pipeline, the pasted data block for A2)
  derived               one arithmetic step (+, -, x, /, ratio - 1) from two inputs: inputs are the retrieved or
                        user-provided numbers the answer itself shows, plus the whole evidence when it is small
                        (<= DERIVE_POOL values; a large price series would make almost anything "derivable")
  reference_supported   not traced to the run's evidence, but equal to an independent oracle value for the item
  unsupported           none of the above, in a run that had evidence (B, pipeline, A2)
  unverifiable          none of the above, in a run with no evidence at all (A, the no-tool LLM): its provenance
                        cannot be checked, which is not the same as being wrong

Separately, `contradicts_reference` marks numbers Score 1 found wrong (a contradiction, a misattributed or prohibited
value). For A this is the factual-error view: unverifiable says nothing about correctness; contradicts_reference does.

Metrics (per answer, summed per config by bank_report.py):
  numerical_claims       numbers that are not contextual and not user-provided
  unsupported            count of class unsupported (A: reported as unverifiable instead)
  unsupported_rate       unsupported / numerical_claims, pooled over a config's answers
  answers_with_unsupported  share of answers with at least one unsupported number

What it cannot establish: that a supported number is the right number (Score 1 does that), that an unsupported number
is wrong (it may be correct but untraced, e.g. a two-step calculation), or anything about numbers written in words.
"""

from __future__ import annotations

import itertools
import re

from agent import loop
from evals import graders

DERIVE_POOL = 200   # evidence values used as derivation inputs only when there are at most this many
MAX_EVIDENCE = 20000

_WINDOW_AFTER = re.compile(r"^\s*[- ]?(?:year|yr|month|day|week|quarter)s?\b", re.I)
_CONFIDENCE_AFTER = re.compile(r"^\s*(?:confidence|one-sided|two-sided|var\b|value at risk|cvar|expected shortfall|"
                               r"level|quantile|percentile)", re.I)
_IDENT_BEFORE = re.compile(r"(?:\bFY\s?|\bQ|\b10-|\bForm\s|\bItem\s|\bS&P\s|\bSection\s|#)$", re.I)


def evidence_numbers(*records) -> list[float]:
    """Distinct absolute values of every number in the records, as the validator reads them (loop._payload)."""
    values = set()
    for record in records:
        if record is None:
            continue
        text = record if isinstance(record, str) else loop._payload(record)   # a data block is read whole
        for token in loop._NUMBER.findall(text):
            try:
                values.add(abs(float(token.replace(",", ""))))
            except ValueError:
                continue
            if len(values) >= MAX_EVIDENCE:
                break
    return sorted(values)


def _targets(n: dict) -> list[tuple[float, float]]:
    """(value, half display step) for every unit reading of the shown number."""
    v, step = abs(n["value"]), 0.5 * 10 ** -n["decimals"]
    out = [(v * n["scale"], step * n["scale"])]
    if n["scale"] != 1.0:
        out.append((v, step))          # a tool may return 47.1 with "billion" as a separate field
    if n["percent"] or n["points"]:
        out.append((v / 100, step / 100))
    if n["bps"]:
        out += [(v / 100, step / 100), (v / 10000, step / 10000)]
    return out


def _close(value: float, target: float, half: float) -> bool:
    return abs(value - target) <= half + 1e-9 * max(1.0, abs(target))


def _in_pool(n: dict, pool: list[float]) -> bool:
    return any(_close(p, t, h) for t, h in _targets(n) for p in pool)


def _derivable(n: dict, inputs: list[float]) -> bool:
    inputs = sorted(set(abs(x) for x in inputs if x))[: DERIVE_POOL * 2]
    for (t, h) in _targets(n):
        for a, b in itertools.permutations(inputs, 2):
            for r in (a + b, a - b, a * b, a / b, a / b - 1):
                if _close(abs(r), t, h):
                    return True
    return False


def _contextual(n: dict, text: str) -> str | None:
    if n["year"]:
        return "year"
    after, before = text[n["end"]:], text[: n["start"]]
    unitless = not (n["percent"] or n["currency"] or n["scale"] != 1.0 or n["points"] or n["bps"] or n["multiple"])
    if unitless and n["decimals"] == 0 and _WINDOW_AFTER.match(after):
        return "window"
    if n["percent"] and n["value"] in (90, 95, 97.5, 99, 99.9) and _CONFIDENCE_AFTER.match(after):
        return "confidence level"
    if _IDENT_BEFORE.search(before):
        return "identifier"
    if unitless and n["decimals"] == 0 and 0 <= n["value"] <= 12:
        return "count or list number"
    return None


def _value_of(n: dict) -> float:
    return abs(n["value"]) * n["scale"]


def classify(answer: str, question: str, evidence: list[float] | None, reference: list[dict] | None = None,
             score1_checks: dict | None = None) -> dict:
    """evidence: None when the system had none (A); a list (maybe empty) otherwise."""
    doc = graders._Doc((answer or "").translate(graders._QUOTES))
    given = graders._ignored_values(question)
    q_numbers = [_value_of(x) for x in graders.extract_numbers(question or "")]
    ref_values = []
    for e in reference or []:
        try:
            ref_values.append(abs(float(e["value"])))
        except (KeyError, TypeError, ValueError):
            continue
    wrong = _wrong_shown(score1_checks or {})
    rows = []
    for n in doc.numbers:
        text = n["sentence"]
        cls = None
        reason = _contextual(n, text)
        if reason:
            cls = "contextual"
        elif abs(n["value"]) in given or _in_pool(n, q_numbers):
            cls = "user_provided"
        elif evidence and _in_pool(n, evidence):
            cls = "retrieved"
        rows.append({"raw": n["raw"], "class": cls, "why": reason, "number": n})
    shown_inputs = [_value_of(r["number"]) for r in rows if r["class"] in ("retrieved", "user_provided")]
    small_evidence = list(evidence) if evidence and len(evidence) <= DERIVE_POOL else []
    for r in rows:
        if r["class"]:
            continue
        n = r["number"]
        if _derivable(n, shown_inputs + q_numbers + small_evidence):
            r["class"] = "derived"
        elif ref_values and _in_pool(n, ref_values):
            r["class"] = "reference_supported"
        else:
            r["class"] = "unverifiable" if evidence is None else "unsupported"
    out_rows = [{"raw": r["raw"], "class": r["class"], "why": r["why"],
                 "contradicts_reference": r["raw"] in wrong} for r in rows]
    claims = [r for r in out_rows if r["class"] not in ("contextual", "user_provided")]
    counts = {c: sum(1 for r in out_rows if r["class"] == c) for c in
              ("contextual", "user_provided", "retrieved", "derived", "reference_supported", "unsupported", "unverifiable")}
    return {"numbers": out_rows, "counts": counts, "numerical_claims": len(claims),
            "unsupported": counts["unsupported"], "unverifiable": counts["unverifiable"],
            "contradicts_reference": sum(1 for r in out_rows if r["contradicts_reference"]),
            "evidence": "none" if evidence is None else f"{len(evidence)} values"}


def _wrong_shown(checks: dict) -> set[str]:
    wrong = set()
    for v in checks.get("values") or []:
        wrong.update(v.get("contradictions") or [])
        if not v.get("matched"):
            wrong.update(r["shown"] for r in v.get("rejected") or [])
    wrong.update(p.get("shown") for p in checks.get("prohibited_values") or [])
    wrong.update(checks.get("invented_figures") or [])
    return {w for w in wrong if w}


def for_run(item, run: dict, score1_checks: dict | None = None) -> dict:
    """Pick the run's evidence by system and classify its answer."""
    detail = run.get("detail") or {}
    system = run.get("system")
    if system == "standalone":
        evidence, source = None, "none (no tools)"
    elif "evidence_numbers" in detail:
        evidence, source = detail["evidence_numbers"], "full tool returns"
    elif system == "standalone_data":  # A2 runs saved before evidence was recorded: the data block is not stored
        evidence, source = None, "not recorded (re-run A2 to check provenance)"
    else:  # runs saved before evidence was recorded: the telemetry previews (cut at 2,000 characters)
        evidence = evidence_numbers([t.get("preview") for t in run.get("tools") or [] if not t.get("error")])
        source = "tool previews (truncated; overstates unsupported)"
    out = classify(run.get("answer") or "", item.question, evidence, item.expected, score1_checks)
    out["evidence_source"] = source
    return out
