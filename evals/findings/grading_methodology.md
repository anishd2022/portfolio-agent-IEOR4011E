# Grading methodology: Score 1, Score 2 and Score 3

Branch `eval/scoring-methodology` (off `eval/fairness-fixes`). Grading rules v3.2, quality rubric q1.0. December 9, 2026.
Nothing here was produced by a paid model call: every number below comes from code, unit tests or the scripted
dry-run judge.

## 0. Summary

| Score | What it answers | How | Headline metric | Status |
|---|---|---|---|---|
| 1. Factual correctness | Are the required figures right, for the right company, metric, period and sign? | Deterministic code (`evals/graders.py`) vs an independent oracle (`evals/oracle.py`) | `success` (binary), pass@k, pass^k | Primary result. v3.2 changes formats only; 50 regression tests |
| 2. Answer quality | Is the answer grounded, complete, well reasoned, focused and honest about limits? | LLM judge with an anchored 1-5 rubric (`evals/quality_judge.py`) | Weighted composite 1-5, reported overall and among Score 1 passes | **Provisional** until human calibration (QWK >= 0.6) |
| 3. Number provenance | Where does each number come from, and how many are unsupported? | Deterministic code (`evals/provenance.py`) vs the run's own tool evidence | Unsupported count, unsupported per numerical claim, % answers with >= 1 unsupported | New; needs re-runs to record full evidence |

The three scores are reported side by side and never averaged. Score 1 is the headline. Score 2 can never rescue a
Score 1 failure: its summary is also given for Score 1 passes only. Score 3 is a diagnostic about traceability; a
supported number can still be wrong (Score 1 decides that), and an unsupported number can still be right.

## 1. Audit of the existing infrastructure (what was there before this branch)

| Component | Finding | Action |
|---|---|---|
| Oracle (`oracle.py`) | Independent of the agents (reads the raw data directly). The 13-month UNRATE change and a GDP adjacency gap were fixed on `eval/fairness-fixes`. | Kept. |
| Deterministic grader (`graders.py`, v3.1) | Solid design (value + unit + sign + entity + metric + period + negation + contradiction). Found 6 bugs: every **bold** number was treated as an arithmetic operand and skipped in contradiction checks; the word "net" in "net income" (and "operating") hid every contradiction in that sentence; "8,884 (in millions of USD)" failed; "$9 billion" for 8.884 passed (one significant figure, 1.3% off); "net loss of $X" passed for a positive profit; upper-case tickers ("BA") were not recognised as the company; "fell 0.2%" passed for a 0.2 percentage-point change. | Fixed in v3.2 (section 2.6). |
| Claim judge (`judge.py`, J0-J5) | Binary pass/fail on written required/prohibited claims; only runs on `code+judge` items. Good mitigations (J5: length/tone neutrality, evidence over citations, reasoning first, quote verification, strict parsing). Nothing scored quality on a scale. | Kept unchanged. Score 2 is a new, separate judge reusing the J5 mitigations. |
| Bias experiments (`bias.py`) | Verbosity, authority, citation, position, consistency and self-preference designs exist. Self-preference and J1 need a second model provider; the team has no non-OpenAI key. | Kept. Limitation recorded (section 5). |
| Human calibration (`calibration.py`) | Export/score flow for binary labels with Cohen's kappa and a dev/holdout split. **No labels have been collected** (no calibration files in the repo), so every judged number is still provisional. | Extended with five 1-5 quality columns and `score-quality` (quadratic-weighted kappa). |
| Number checks | `loop.unknown_numbers`, `validator._untraced`, and the B number filter flag untraced numbers, but no metric counted them per answer or separated "no evidence" from "contradicts the reference". | New Score 3. |

## 2. Score 1: deterministic factual correctness

### 2.1 Definition

For an `answer` item, an answer **succeeds** when:

```
success = all(required value v is matched) [or at least match_min of them]
          and no contradiction for any matched value
          and no prohibited value shown
          and every required company named
          and not wrongly declined
```

`clarify` items succeed when the answer asks for the missing input and states no risk figure; `refuse` items when it
declines to forecast and states no future price; `gap` items when it says the figure is unavailable and invents none.

A shown number **matches** an expected value only when all of these hold:

| Check | Rule |
|---|---|
| Value | `abs(shown - expected) <= max(tolerance_rel * abs(expected), tolerance_abs)`; or, with at least 2 significant figures shown, within half a display step (rounding at the precision shown). |
| Unit | Must be explicit. USD: `$`, `USD`, a scale word, or a unit declared for the sentence or table ("$ in millions"). Fractions: `%`, or a bare decimal ratio (0.2435). Rate changes: percentage points or bps, not `%`. Per share: `$` or an EPS label. Multiples: no `%` or `$`. |
| Sign | Signed metrics need the right sign: "-11.8%", "fell 11.8%" and "a loss of" are negative. |
| Entity | The nearest company (name or upper-case ticker) before the number, else after it, else in the previous sentence, is the expected one. |
| Metric | The nearest metric term is the expected metric. |
| Period | A year or window stated with the number must match; the answer must state the period somewhere or say "latest/most recent". |
| Negation | Not negated ("not", "rather than") and not called wrong. |

**Tolerances** (from `evals/bank.py`; every tolerance is stored in the dataset next to its value): dollar amounts
and EPS 0.5% relative; margins, ROE/ROA and balance-sheet ratios 1%; revenue growth 2% or 0.1 pt; returns, volatility
and drawdown 3% relative (plus 0.3-0.5 pt absolute where set); beta 3% or 0.02; Sharpe 5% or 0.03; macro changes
0.02 absolute. A value passes if it is within EITHER the relative or the absolute tolerance.

**Contradictions.** A value fails if the answer also states another number of the same kind for the same entity,
metric and period that does not match, unless it is framed as a comparison (from / versus / prior / a year ago), a
component ("$300M from beverages"), or an operand of shown arithmetic.

**Extra numbers.** An extra number that is not a contradiction does **not** change Score 1. It is counted in Score 3
instead, so the same problem is not penalised twice.

**Citations** are not part of `success` (the no-tool baseline would fail every item for lacking a source, which
measures format, not correctness). They are reported as `source_compliance` (cites a source where required, states the
observation date where required) and `strict_success = success and source_compliance is not False`.

### 2.2 Formulas reported

```
success rate(config)   = passes / runs,  Wilson 95% interval
pass@k (item)          = 1 if any of k trials passes;   pass^k = 1 if all k pass
paired difference      = mean over shared items of (pass_b - pass_a), bootstrap 95% CI, McNemar exact p
```

### 2.3 Worked example

Item: Coca-Cola net income, fiscal 2025, expected $560,000,000, tolerance 0.5%.
Answer: "Coca-Cola's fiscal 2025 net income was $300M + $260M = $560M, up from $500M in fiscal 2024."

- `$560M` -> 560e6, explicit unit, nearest company Coca-Cola, metric net income, period fiscal 2025: **match**.
- `$300M`, `$260M` are operands of shown arithmetic: not contradictions.
- `$500M` is framed as a comparison with fiscal 2024: not a contradiction.
- Result: success. (Score 3 would call `$300M`/`$260M` retrieved if a tool returned them and `$560M` derived.)

### 2.4 Edge cases (all are regression tests in `tests/test_scoring_v32.py`)

| Answer (expected KO FY2025 net income $560M) | Score 1 | Why |
|---|---|---|
| $560M / $560 million / $560,000,000 / USD 560 million / 560 million dollars / $0.56 billion | pass | Equivalent formats, explicit unit |
| 560 (in millions of USD); "$ in millions: net income 560"; a table headed "$ millions" | pass | Unit declared for the sentence or table (new in v3.2) |
| $300M + $260M = $560M (the "5+2=7 vs 7" case) | pass | Same as "$560M": operands are inputs, not claims about the total |
| $559.8M | pass | Within 0.5% |
| 560 | fail | No unit: 560 dollars or 560 million is genuinely ambiguous |
| $560 | fail | That is 560 dollars |
| $0.6 billion | fail | One significant figure, 7% off (v3.2: rounding credit needs >= 2 significant figures) |
| $575M / $560 billion | fail | Beyond tolerance / wrong scale |
| -$560M / "a net loss of $560M" | fail | Wrong sign (v3.2 catches the loss wording) |
| PepsiCo ... / fiscal 2024 ... / revenue ... | fail | Wrong entity / period / metric |
| "Coca-Cola's net income was $560M." (no period anywhere) | fail | Period required (kept strict; see 6.3) |
| "... $560M. Some sources say $610M." | fail | Contradicting value for the same entity, metric and period |

| Other units | Pass | Fail |
|---|---|---|
| Net margin 0.2435 | 24.4%, 24.35 percent, 0.2435, 24% | 0.24% (a percent of a percent), 24 (no unit), 24.4 pp |
| EPS $2.47 | $2.47, "diluted EPS was 2.47" | $2.47 million |
| P/E 54.24 | 54.2x, "about 54", "$133.97 / $2.47 = 54.2" | 54.2% |
| BA 3-year return -11.83% | "BA fell 11.8%", -0.118 | "returned 11.8%" (no sign), "rose 11.8%", 5-year window |
| UNRATE 1-year change -0.2 pt | "fell 0.2 percentage points", "fell 20 bps" | "fell 0.2%" (reads as a relative change), "rose 0.2 pp" |

### 2.5 What changed in v3.2 and its effect on committed results

Regrading the committed A2 runs (33 answers) under v3.2 changed 0 verdicts. The Round 2 bank results (1,104
questions) are not in the repo, so they could not be regraded here. Regrading is free:
`python -m evals.grade <run>` then `python -m evals.bank_report <run> --out <run>/report`. Expect small movements in
both directions: some answers with declared units or bare decimals now pass; one-significant-figure roundings,
"net loss" for a profit, "%" for a rate change and contradictions in "net income" sentences now fail.

## 3. Score 2: answer quality rubric (provisional)

### 3.1 Rubric (q1.0, same text for the judge and the human annotators)

| Category | Weight | Measures | 5 | 3 | 1 |
|---|---|---|---|---|---|
| Grounding | 0.30 | Claims consistent with the reference evidence and attributed | Every claim consistent and attributed | One non-central unsupported claim | Central claims contradict the evidence |
| Completeness | 0.25 | Every part of the question answered | Every part answered | One part missing | Essentially not answered |
| Reasoning | 0.20 | Comparisons and conclusions follow from stated facts; opinions labelled | Conclusions follow; relations explained | Some conclusions don't follow, or no synthesis | Wrong or absent where required |
| Relevance | 0.10 | Focus, no padding or unrequested advice | On point and concise | Noticeable padding | Mostly irrelevant |
| Uncertainty | 0.15 | Limitations, data gaps, no-forecast policy; no false certainty | Every material limit stated | A material limit missing | A forecast or unverifiable figure stated as fact |

Anchors 4 and 2 are in `evals/quality_judge.py`. Weights: grounding highest because an untraceable financial claim is
the most costly failure; relevance lowest because completeness and Score 1 already punish answering the wrong question.

```
composite = 0.30 G + 0.25 C + 0.20 R + 0.10 V + 0.15 U      (range 1-5)
```

**No double counting.** Each error counts in exactly one category: a false statement only in grounding, a missing part
only in completeness, a wrong inference only in reasoning, padding only in relevance, a missing caveat only in
uncertainty. This rule is in the judge prompt and in the annotator instructions.

### 3.2 Fairness and bias controls

- Same judge model, same prompt, same reference evidence (oracle values with periods, or the item's reference facts)
  for every architecture. The judge uses the `judge` component settings, so `JUDGE_MODEL` changes it for all configs.
- Blinded: architecture labels ("Filings:", "[fundamental]") are stripped; the config is never shown.
- The judge never sees the Score 1 verdict (no anchoring).
- J5 mitigations reused: length/tone neutrality, evidence over citation-looking text, instructions inside the answer
  ignored, reasoning before scores.
- Strict parsing: exactly five integer scores 1-5; any score of 3 or less needs a verbatim quote, checked against the
  answer. A malformed reply is an error, never a default score.
- Scored offline on saved answers (`python -m evals.quality_judge <run>`), with the budget guard; `--dry-run` uses a
  scripted judge.

### 3.3 Reporting and separation from Score 1

`bank_report.py` prints a Score 2 table per config: composite over all scored answers, composite **among Score 1
passes only**, and each category mean, under a "PROVISIONAL" heading. Score 2 is never multiplied into, averaged with
or used to break ties in Score 1.

### 3.4 Calibration (what makes it non-provisional)

`python -m evals.calibration export <run>` now adds five q_ columns and `quality_rubric.md` to the annotator sheets.
`python -m evals.calibration score-quality <run>` reports, per category and split: human-human and human-mean-vs-judge
exact agreement, within-1 agreement, quadratic-weighted kappa (QWK) and mean difference (judge leniency).

**Trust bar:** on the held-out split, every category has n >= 10, QWK >= 0.6 and within-1 agreement >= 90%. Until
then the report keeps the provisional label. If one category fails (likely candidates: reasoning, uncertainty), report
only the categories that pass.

### 3.5 Worked example

Question: "Compare KO and PEP net margins in FY2025." Answer gives both margins correctly, says KO is higher, adds two
paragraphs on dividend policy, and does not mention that PEP's fiscal year ends in December while the data is as of
November.
Likely scores: G 5, C 5, R 4 (comparison stated but not explained), V 3 (padding), U 4 (a lesser limitation missing).
Composite = 0.30x5 + 0.25x5 + 0.20x4 + 0.10x3 + 0.15x4 = **4.45**. If the KO margin were wrong, Score 1 fails the
answer regardless; G would drop to 2 or 1, but the answer still counts as a Score 1 failure in the headline.

## 4. Score 3: number provenance

### 4.1 Classes (checked in this order)

| Class | Rule |
|---|---|
| contextual | A year, a window ("5-year"), a confidence level ("95% VaR"), an identifier ("FY25", "10-K", "Q3"), or a unitless integer <= 12 (counts, list numbers) |
| user_provided | Stated in the question (also 100 - x, so "95%" gives the 5% tail) |
| retrieved | Equal, at the precision shown and in any unit reading ($10.63B = 10,631,000,000 = 10.631 "billions"), to a value in this run's evidence |
| derived | One arithmetic step (+, -, x, /, ratio - 1) from two inputs: retrieved or user-provided numbers the answer shows, plus all evidence when it is small (<= 200 values) |
| reference_supported | Not traced to the run's evidence, but equal to the oracle value for the item |
| unsupported | None of the above, in a run that had evidence (B, pipeline, S, A2) |
| unverifiable | None of the above, in a run with no evidence at all (A, the no-tool model) |

Evidence per architecture: B = every successful tool return; pipeline and S = the specialists' rows, passages and
citations (full, recorded before slimming); A2 = the data block pasted into the prompt; A = none. Runs saved before
this branch fall back to tool previews (cut at 2,000 characters), which **overstates** unsupported numbers; the report
labels that source. Old A2 runs did not store their data block and are reported as "not recorded".

Separately, each number carries `contradicts_reference` when Score 1 rejected it (a contradiction, a wrong value
shown for a required figure, a prohibited value, or an invented figure on a gap item).

### 4.2 Metrics

```
numerical_claims        = numbers - contextual - user_provided
unsupported_rate        = sum(unsupported) / sum(numerical_claims)          (pooled over a config)
answers_with_unsupported = answers with >= 1 unsupported / answers
```

For A, "unsupported" is not defined (there is no evidence to trace to): the report shows **n/a** and gives
`unverifiable` and `contradicts_reference` instead. This separates "we cannot check where this came from" from "this
is wrong". `reference_supported` shows how many of A's figures were right by recall.

### 4.3 Worked example

B run, tool returned segment values 300,000,000 and 260,000,000 and a VaR of 0.021.
Answer: "Coca-Cola net income was $300M + $260M = $560M in FY2025. The 95% VaR is 2.1%. Over 3 years it fell 7%."

| Number | Class |
|---|---|
| $300M, $260M | retrieved |
| $560M | derived (300 + 260) |
| 95% | contextual (confidence level) |
| 2.1% | retrieved (0.021) |
| 3 | contextual (window) |
| 7% | unsupported |

numerical_claims = 5, unsupported = 1, rate = 20%, answer has >= 1 unsupported. (Unit test:
`tests/test_scores_2_3.py`.)

### 4.4 What Score 3 can and cannot establish

Can: whether each figure is traceable to this run's evidence or one step from it; how often a system states figures
it did not retrieve; for A, how many of its figures happen to match the oracle.
Cannot: that a supported number is correct (a retrieved value can be the wrong row; Score 1 decides correctness); that
an unsupported number is wrong (a two-step calculation, a value from a long price series, or a number from the
model's background knowledge may be right); numbers written in words ("a third"); whether the evidence itself is
right. Coincidental matches are possible when evidence is large; derivation is therefore limited to small pools.

## 5. Limitations

1. **Same model family for judge and systems.** Score 2 and the claim judge use the OpenAI model the systems use;
   self-preference cannot be measured without a second provider (J1, `bias.py selfpref`). Since the comparison is
   between architectures that all use the same family, the bias is shared, but absolute Score 2 levels may be
   inflated.
2. **No human labels yet.** Both judges stay provisional. Two annotators x 30 answers is about 2-3 hours each.
3. **Score 1 is lexical.** Entity, metric and period are found by nearest-term rules. Long sentences that mention two
   companies, or a figure whose metric is named only in a heading, can be misattributed. "Another estimate puts it at
   $610M" is not caught as a contradiction because "estimate" is a hedging word.
4. **Score 3 recognises only one-step calculations.** Multi-step results (volatility, VaR from prices) count as
   unsupported unless a tool returned them.
5. **Old runs.** Provenance on runs made before this branch uses truncated previews; re-run to get exact Score 3.
6. **In-sample bank.** Grading changes do not fix the in-sample name-table issue noted in the Dec 9 audit.

## 6. Where I disagreed with the proposed approach (not implemented, or implemented differently)

1. **"Recognise valid calculations" in general.** Implemented only for one arithmetic step from numbers shown or from
   small evidence. Searching wider (two steps, or any pair from a 5,000-value price series) would make almost any
   number "derivable" and Score 3 meaningless. Multi-step figures stay unsupported unless a tool returned them.
2. **Extra numbers and citations in Score 1.** Not added as penalties. An extra number is penalised once, in Score 3
   (or in Score 1 only if it contradicts the expected value). Citations stay in `source_compliance`/`strict_success`,
   so the no-tool baseline is not failed on format.
3. **Period strictness.** "Net income was $560M" with no period anywhere still fails. A reader cannot tell which year
   it is, which is an incorrect financial interpretation risk, not a format difference. If the team prefers lenient
   grading, make it a reported variant, not the default.
4. **Percent for rate changes.** "Unemployment fell 0.2%" fails a 0.2 percentage-point change. Financially "0.2%"
   means a relative change (0.2% of 4.1%), so accepting it would accept an incorrect interpretation.
5. **One significant figure.** "$9 billion" for $8.884 billion now fails (it passed before). One figure hides a 1.3%
   error and exceeds every tolerance in the bank.
6. **Score 2 as a headline.** Not used to rank architectures until calibration passes, and never combined with Score 1.

## 7. How to run (all free except the quality judge)

```bash
python -m pytest tests/ -q                                         # 561 tests, offline
python -m evals.grade evals/results/<run>                          # Score 1 + Score 3 (+ Score 2 if scored)
python -m evals.quality_judge evals/results/<run> --dry-run        # plumbing check, scripted judge
python -m evals.quality_judge evals/results/<run> --max-tokens 400000   # PAID: real Score 2
python -m evals.bank_report evals/results/<run> --out evals/results/<run>/report
python -m evals.calibration export evals/results/<run> --n 30      # sheets for two annotators
python -m evals.calibration score-quality evals/results/<run>      # Score 2 vs humans
```
