# Table D: individual specialist performance

Standalone = the specialist given a well-formed request (no coordinator, validator or compiler). LLM = the standalone LLM (config A) on the same questions. In-pipeline = the same agent's own text inside C1 runs, graded on its share of each answer. Code-graded items only; the qualitative item (SF5) needs the offline judge and is excluded here.

| Agent | Standalone success | LLM success (same Qs) | Numerical accuracy | pass@3 | pass^3 | pass^5 | Tokens/query | Latency (s) | Cost ($) | In-pipeline success | In-pipeline pass^3 | Called when needed | Top failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fundamental | 68.8% | n/a | 65.6% | 71.9% | 65.6% | n/a | 2,875 | 5.63 | 0.000197 | n/a | n/a | n/a | wrong_or_missing_value |
| macro | 76.2% | n/a | 76.2% | 85.7% | 71.4% | n/a | 3,522 | 3.32 | 0.000303 | n/a | n/a | n/a | misattributed_value |
| quant | 63.6% | n/a | 58.3% | 68.2% | 54.5% | n/a | 5,450 | 3.68 | 0.000402 | n/a | n/a | n/a | wrong_or_missing_value |
