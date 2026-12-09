"""The pipeline's untraced-number filter, applied to a baseline's answer.

The pipeline's compiler drops every sentence whose number no tool returned (agent/graph/compiler.py, `_checked`,
using the validator's `_untraced`). Config B already records the same numbers (`LoopResult.unverified`) but used to
keep them in its answer, so "invented numbers 7 vs 81" measured this filter as much as the architecture.

filter_answer() applies the same check, with the same matching rules (`agent.loop.unknown_numbers` and the
validator's list/count/year exemption), sentence by sentence, keeping line breaks so lists survive.

Where it applies: only where the evidence is comparable to the pipeline's, i.e. the values tools returned during
the run (config B). Not A (no tools, no evidence) and not A2: A2 is asked to do its own arithmetic on raw data, so
its correct computed figures are, by design, not in its evidence and would all be dropped.
"""

from __future__ import annotations

import re

from agent.graph.validator import _trivial
from agent.loop import unknown_numbers

# The compiler's sentence split (agent/graph/compiler.py `_SENTENCE`), applied within each line.
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[\"'])")
EMPTY = "No statement in the answer could be checked against the tool results."
# Citation labels the answer rules ask for ("(KO 10-K FY25)"). The pipeline's compiler receives these labels in
# its Sources list, so they are part of its evidence; B builds them itself, so they are masked before checking.
_CITATION_LABEL = re.compile(r"\b(?:FY\s?\d{2,4}|10-[KQ]|20-F|8-K)\b", re.I)


def untraced(sentence: str, evidence: object, context: str) -> list[str]:
    checked = _CITATION_LABEL.sub(" ", sentence)
    return [t for t in unknown_numbers(checked, [evidence, context]) if not _trivial(t, checked)]


def filter_answer(text: str, evidence: object, context: str) -> tuple[str, dict]:
    """(filtered text, report). report: sentences, dropped (count), dropped_numbers."""
    lines_out, dropped, numbers, total = [], 0, [], 0
    for line in (text or "").splitlines():
        if not line.strip():
            lines_out.append(line)
            continue
        indent = line[: len(line) - len(line.lstrip())]
        kept = []
        for sentence in _SENTENCE.split(line.strip()):
            if not sentence.strip():
                continue
            total += 1
            bad = untraced(sentence, evidence, context)
            if bad:
                dropped += 1
                numbers.extend(bad)
            else:
                kept.append(sentence)
        if kept:
            lines_out.append(indent + " ".join(kept))
    filtered = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip()
    if total and not filtered:
        filtered = EMPTY
    return filtered, {"sentences": total, "dropped": dropped, "dropped_numbers": numbers}
