# Proposed architecture experiments (not implemented)

Goal: find the **most cost-effective** architecture, not to show multi-agent wins. Each variant changes one thing
relative to C1, is graded by the same code grader and judge, and is compared on success, pass^k, tokens, latency and
cost per success. IDs are reserved in `evals/configs.py` (`RESERVED`); existing IDs are unchanged.

**How each plugs in:** write one builder in `evals/variants.py` that returns a compiled graph (as C6 already does),
then add one entry to `CONFIGS` with `"graph": "evals.variants:<builder>"`. The runner, graders, metrics, reports,
specialist extraction and validator recovery work unchanged. Production code stays untouched until a variant earns
promotion.

| ID | Change vs C1 | Hypothesis | Main risk | Primary metrics |
|---|---|---|---|---|
| C7 | **Conditional AI validation:** run the judge only for multi-agent, comparison or qualitative plans; code checks only for single-figure lookups | Same success, ~1 fewer call per simple query | Misses a wrong-company or wrong-period lookup (code can't see those) | success on simple_fact/single_domain, validator tokens, false acceptance on labelled cases |
| C8 | **Direct return:** if one specialist ran and passed code checks, return its text without the LLM compiler | Same success, 1–3 fewer calls and lower latency on single-agent questions | Raw specialist text may be less direct, or may miss the answer-format rules | success, tokens/success, latency; judge clarity score (provisional) |
| C9 | **Conditional compilation:** LLM compiler only when ≥ 2 agents answered; otherwise stitch | Keeps synthesis quality where it matters, saves calls elsewhere | Same as C8 for single-agent answers | success by complexity; cost per success |
| C10 | **Upfront dependency planning:** the coordinator emits an ordered plan (EPS → P/E) executed without a validator round trip | Removes one coordinator call and one validator pass on dependent questions | A planning error is not caught until the end | success and latency on multi_domain_dependent |
| C11 | **No-progress termination:** stop revising when a round fills no new gap or repeats the same feedback (cap stays as a safety limit) | Same success, fewer wasted rounds on unfillable gaps | Stops one round too early when a second try would have worked | revisions/run, failures at the cap, tokens/success |
| C12 | **Adaptive routing:** a cheap rule (or one small call) sends single-domain lookups to a lightweight path (one specialist + code checks, or B) and the rest to the full pipeline | Most of B's cost with most of C1's reliability | Misrouting complex questions to the light path | Pareto position (success vs cost); success by complexity |

## Order of work after the CA review

1. Use the preliminary A/B/C1 results by complexity to see where C1's extra cost buys nothing (likely simple_fact).
2. Build C8/C9 first (simplest, largest saving on the most common questions), then C7, C11, C10, C12.
3. Run every variant on the same 33 items × 5 trials; compare against C1 and B with the paired bootstrap.
4. Promote a variant into production only with the owner's agreement, through a normal PR.
