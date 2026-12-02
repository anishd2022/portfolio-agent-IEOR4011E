# Architecture audit: coordinator, validator, compiler, record

2 Dec 2026, code on main at `a833e81` (no production code changed). Model-call counts come from scripted runs of the
real graph with counting fakes, not from the paid model.

## Model calls per question (excluding each specialist's own tool loop, which is ≥ 2 calls per agent)

| Question shape | Coordinator | Validator AI judge | Compiler | Fixed overhead vs single agent (B) |
|---|---|---|---|---|
| One specialist, passes first time | 1 | 1 | 1 (up to 3 if its draft fails the number check) | +3 calls |
| Dependency (EPS → P/E), one revision | 2 | 1 (skipped on the round code checks failed) | 1 | +4 calls, +1 specialist run |
| Refusal / clarifying question | 1 | 0 | 0 | about the same as B |
| Gap nobody fills, to the cap | 3 | 0–1 | 1 | +2 rounds of agents |

## (a) Correctness issues

None found in the graph. Checked: results are reset per question (`__reset__`); a re-run agent replaces only its
own result; a first-round refusal skips the validator and compiler; the revision cap is enforced.
**Evaluation-side issues found and fixed on this branch** (earlier sessions): a C5 cap patch that raced under
concurrency, judge/compiler env inherited from the shell, failed-attempt tokens dropped, timed-out runs lost.

## (b) Obvious inefficiencies (no experiment needed to see them; measure before changing)

1. **The compiler always calls the model**, even when a single specialist already wrote a checked, cited answer.
   That's +1 to +3 calls on the most common question type.
2. **The AI judge runs on the last allowed round** when code checks pass. Its problems can no longer open a round;
   they only become notes for the compiler.
3. **Every revision round re-runs the coordinator**, even when the feedback is "recheck the same agent" or the gap's
   owner is fixed by `GAP_OWNER`, which a rule could route.
4. **Two number checks overlap.** The validator sends back untraced numbers; the compiler drops sentences with
   untraced numbers again, then re-checks its own draft. The second check only matters after the cap, or for the
   compiler's own text. That's defensible as defence in depth, but it is redundant on the common path.
5. **The judge reads every agent's full text and gaps**; context grows with the number of agents and rounds.
6. **Coordinator prompt line 35** still lists 10 companies for filing search (embeddings now cover all of them).
   This may under-route Fundamental. It's Anish's file, so it's reported, not changed.

## Existing mechanisms that already address some of this

The judge is skipped whenever a code check already failed. Gaps whose owner already answered are not sent back.
`VALIDATOR_JUDGE=off` and `VALIDATOR_COMPOSE=stitch` already switch off the two optional model calls. The coordinator
plans known dependencies (P/E asks Fundamental first). `record` makes no model call.

## Questions asked in the brief

- **Is the compiler needed for single-specialist answers?** Not obviously: the specialist's text has passed the same
  number check. Whether its rewriting improves graded success or clarity is an experiment (C8, C9).
- **Is deterministic validation sufficient for some queries?** On labelled cases, code checks caught every mechanical
  defect with no false rejections, and none of the semantic ones (evals/results/validator). So the answer is yes for
  single-figure lookups whose company and period are fixed by the request, and no for comparisons and qualitative
  answers. Test with C7.
- **Does record need to be a separate node?** It has no model call and costs nothing measurable. It exists for
  multi-turn memory in Studio. Folding it into the compiler saves no tokens. Keep it.
- **Unnecessary revision rounds?** Up to 2 extra rounds are spent when a gap can never be filled (e.g. an
  unsupported series). A no-progress rule would stop after the first unchanged round (C11).

## (c) Alternatives that need controlled experiments

See `architecture_experiments.md` (C7–C12). They're not implemented; we'll pick them after the preliminary results and
the CA discussion.
