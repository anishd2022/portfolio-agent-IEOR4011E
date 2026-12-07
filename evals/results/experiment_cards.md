# Experiment cards

## E1. Primary architecture comparison

Source report: `evals/results/prelim/report.md` (not generated yet)

- **Research question:** Does the multi-agent pipeline answer better than a standalone LLM and a single tool-enabled agent, and is the gain worth the extra cost?
- **Hypothesis:** B and C1 both beat A by a wide margin on code-graded items; C1 beats B mainly on multi-domain and dependent questions, at several times B's tokens.
- **Methodology:** 33 items (11 base x 3 wordings), configs A, B, C1, 3 trials (prelim) then 5; code grading; bootstrap CIs over base questions.
- **Expected result:** A < B <= C1 on success; C1 tokens >> B >> A; C1-vs-B gain concentrated in multi_domain_* complexity.
- **Metrics:** Tables A, B, C; pass@k / pass^k; cost per success; incremental cost per additional success; break-even.
- **Actual result:** pending
- **Interpretation:** pending
- **Limitations:** 11 base questions (wide intervals); one model; frozen data; B's combined prompt is new text.
- **Recommended next step:** pending

## E2. Individual specialists

Source report: `evals/results/specialists/specialists.md` (not generated yet)

- **Research question:** How accurate is each specialist when given a well-formed request, versus a standalone LLM, and versus inside the pipeline?
- **Hypothesis:** Each specialist far exceeds the LLM on its domain; in-pipeline success is lower than standalone because of routing and request phrasing.
- **Methodology:** specialists_v1.yaml (14 requests) with configs S and A, 5 trials; in-pipeline grading of each agent's own text in C1 runs.
- **Expected result:** standalone > in-pipeline > LLM; failures attributed mostly to coordinator/compiler on multi-agent items.
- **Metrics:** Table D; attribution of pipeline failures.
- **Actual result:** pending
- **Interpretation:** pending
- **Limitations:** 4-5 questions per agent; one wording each.
- **Recommended next step:** pending

## E3. Runtime validator on labelled outputs

Source report: `evals/results/validator/report.md` (available)

- **Research question:** What does each validation layer catch, and at what false-rejection cost?
- **Hypothesis:** Code checks catch every mechanical defect with no false rejections; the AI judge adds the semantic defects (wrong company, period, sign, incomplete comparison) at some false-rejection cost.
- **Methodology:** 36 labelled cases (18 valid, 18 with one injected defect); deterministic, AI-only and combined modes; AI modes repeated 3x.
- **Expected result:** deterministic recall ~55% (10 of 18 defects are code-targeted), precision ~100%; combined recall higher.
- **Metrics:** precision, recall, F1, false acceptance, false rejection, detection by defect type.
- **Actual result:** deterministic (run 2 Dec, free): precision 100%, recall 55.6%, F1 71.4%, false acceptance 44.4%, false rejection 0%. All 10 code-targeted defects caught; 0 of 8 semantic defects. AI-only and combined: pending.
- **Interpretation:** pending
- **Limitations:** synthetic cases; one defect per case; labels by construction, not by human review.
- **Recommended next step:** Run --mode ai and --mode combined (3 repeats each, about 216 small model calls).

## E4. Validator ablations end to end

Source report: `evals/results/stage3/report.md` (not generated yet)

- **Research question:** Do the AI judge, the revision rounds and the validator node each improve independently graded success enough to justify their cost?
- **Hypothesis:** Revision rounds matter most on dependent questions (P/E); the AI judge adds little on code-graded items but costs one call per round.
- **Methodology:** C1 vs C2 (judge off) vs C5 (no revision rounds) vs C6 (validator bypassed), same items and trials, same code grading.
- **Expected result:** C1 >= C2 >= C5 >= C6 on success; validator tokens a modest share of C1.
- **Metrics:** Table B rows C2/C5/C6 vs C1; validator_eval --recovery (revision rate, recovery, failures at the cap).
- **Actual result:** pending
- **Interpretation:** pending
- **Limitations:** few dependent questions; recovery is observational within C1.
- **Recommended next step:** pending

## E5. Offline judge bias (measurement)

Source report: `evals/results/bias/report.md` (not generated yet)

- **Research question:** How biased is the offline judge, and does mitigation change measured success, pass^k or the measured multi-agent advantage?
- **Hypothesis:** The naive judge (J0) accepts padded, confident and fake-cited answers more often; J5 reduces this and lowers measured success on rubric items; the C1-vs-A advantage on rubric items shrinks slightly.
- **Methodology:** probes (verbosity, authority, citation) on J0/J3/J4/J5 x 3 repeats; pairwise position test (J2 rule); consistency x 5; regrade the same saved answers with J0/J3/J4/J5.
- **Expected result:** verbosity/authority false acceptance J0 > J5; position consistency < 100% for J0; deltas reported per judge.
- **Metrics:** Tables E, F, G1-G3.
- **Actual result:** pending
- **Interpretation:** pending
- **Limitations:** synthetic probes; same model family for all judges until a second key exists; judged results provisional until human calibration.
- **Recommended next step:** pending

## E6. Self-preference (credential-dependent)

Source report: `evals/results/bias/report.md` (not generated yet)

- **Research question:** Do judges favour answers written by their own model family when the evidence and figures are identical?
- **Hypothesis:** Small same-family preference that cross-family judging reduces but does not remove.
- **Methodology:** 3 evidence sets x 2 generator families x 2 judge families, blinded; code checks the figures so quality is controlled.
- **Expected result:** same-family acceptance minus cross-family acceptance > 0 for at least one judge family.
- **Metrics:** Table G4.
- **Actual result:** blocked (no second-provider key)
- **Interpretation:** pending
- **Limitations:** blocked until a second provider's key is configured; tiny sample.
- **Recommended next step:** Add GEN_ALT_* and JUDGE_ALT_* to .env, then python -m evals.bias selfpref.

## E7. Human calibration

Source report: `evals/results/prelim/calibration/report.md` (not generated yet)

- **Research question:** Do the code grader and the judges agree with humans well enough to trust?
- **Hypothesis:** Code grader agreement > 90%; J5 meets the bar (agreement > 80%, kappa > 0.6) on held-out items; J0 does not.
- **Methodology:** 30 blinded answers, 2 independent annotators, dev/held-out split; consensus vs graders.
- **Expected result:** as hypothesis.
- **Metrics:** human-human and human-grader agreement, kappa, false acceptance, false rejection.
- **Actual result:** pending (needs two annotators)
- **Interpretation:** pending
- **Limitations:** 30 items; annotators are team members, not domain experts.
- **Recommended next step:** pending
