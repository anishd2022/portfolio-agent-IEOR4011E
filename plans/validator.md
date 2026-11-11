# Validator agent

TBD. Last updated 10 Nov 2026.

The loop and the guardrails are in [master.md](master.md). This file is only a placeholder until someone builds it. It is built with the coordinator, after the three subagents exist.

Already decided there, so this file should not reopen them:

- It writes the one answer the user sees. A subagent's text is already written by that subagent's chat model. This package still drops any raw fact that has no citation.
- Its input is the original question plus one, two, or three subagent results.
- It stitches text. It does not fetch data and it does not do new arithmetic.
- A number in the answer has to already be in a subagent result, with its citation.
- If EPS and a price are both present but the P/E was never computed, it sends that gap back. It does not divide them.
- Before the user sees the draft, it may ask the coordinator for a missing piece. Cap that at two revisions, then say what is still missing.
- After the user sees the answer, their note goes back to the coordinator, not into this package as a private loop.
- An opinion is allowed when it is labeled and the facts under it are cited. A raw fact with no citation is dropped.

## TODO

- TBD: how an opinion is labeled in the user-facing text.
- TBD: the check that every number in the draft appears in a subagent result.
- TBD: the demo cap on the human loop, shared with the coordinator plan.
- TBD: tests for a fabricated number, an off-topic question, and a missing price that should trigger one revision.
- TBD: who owns this package.
