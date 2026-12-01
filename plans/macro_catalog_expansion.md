# Macro catalog expansion: gated implementation plan

Goal: broaden Macro's point-in-time rate context so the Coordinator can route richer rate-sensitive questions. The catalog provides observations and context; security/portfolio sensitivity estimates remain Quant calculations.

## Proposed additions

| FRED ID | Measure | Role |
| --- | --- | --- |
| `SOFR` | Secured Overnight Financing Rate | Overnight secured funding conditions |
| `DGS5` | 5-Year Treasury Constant Maturity Rate | Intermediate nominal Treasury yield |
| `DFII10` | 10-Year Treasury Inflation-Indexed Security Rate | 10-year real yield |
| `T10YIE` | 10-Year Breakeven Inflation Rate | Market-implied inflation compensation |

Existing `DGS2` and `DGS10` remain in the catalog. The breakeven series is a market measure, not a direct survey or guaranteed forecast of inflation.

## Staged checklist

1. **Add approved catalog metadata and prompt descriptions** (done).
2. **Add tests and fixtures** for all four IDs, metadata, aliases, supported retrieval, unknown-series gaps, and vintage-aware selection; run offline Macro tests (done).
3. **Update project docs and coordinator guidance** so supported series/units/limitations are consistent (done).
4. **Build and validate a candidate point-in-time snapshot** from the official API (done; candidate remains in `/tmp/macro-expanded-candidate`). Backfill is checkpointed. Point-in-time claims are limited to available vintage periods: DGS5 and DFII10 from 2006, T10YIE from 2014, and SOFR from 2019. Never fill earlier gaps with current values or inferred dates. Assembly requires explicit contiguous coverage declarations. The checked-in snapshot remains unchanged.
5. **Add fixed-set questions** for SOFR, nominal-vs-real rates/breakevens, dated historical rate context, and the documented vintage-coverage gaps (done in `evals/canonical_questions_v1.yaml`, IDs M09–M13).
6. **Verify LangGraph pipeline and demo** with the expanded snapshot (offline graph run verified; live-model routing remains unverified because `OPENAI_API_KEY` is not configured in this workspace).

## Gate

After each numbered stage, stop and report changes, evidence, limitations/bottlenecks, and the next proposed stage. Continue only after Cheryl approves.

## API troubleshooting and checkpoint

The official API works for smaller requests: recent requests for SOFR, DGS5, DFII10, and T10YIE succeeded. A full catalog request from 2006 stalled while reading a vintage-observation response, so ingestion now runs one series and one bounded vintage-date window at a time. `--vintage-batch-size` controls how many vintage dates go in each observations API request. A batch size of 100 completed in the observed historical run; use 25 (the regular CLI default) or smaller if the network is slow. Each annual chunk queries the full observation history, writes Parquet and JSON metadata atomically, and is skipped on resume. A timeout leaves completed chunks available. Keep the checked-in snapshot unchanged until each intended series has complete vintage coverage and the candidate is validated.

The standard ingest CLI supports `--vintage-batch-size` (default 25). For a long historical backfill, use the resumable command instead:

```bash
python -m agent.macro.ingest.checkpoint fetch \
  --series SOFR --observation-start 2006-01-01 \
  --vintage-start 2006-01-01 --vintage-end 2026-12-01 \
  --chunk-months 12 --vintage-batch-size 100 \
  --checkpoint-dir /tmp/macro-vintage-checkpoints
```

Repeat the command for `DGS5`, `DFII10`, and `T10YIE`, preserving the same checkpoint directory to resume. The command works backwards from the requested end, one series and one vintage-date range at a time. For one narrower request, set `--vintage-start` and `--vintage-end` to that window and leave `--observation-start`/`--observation-end` at the full observation period so revisions to older observations are captured. If a request fails, rerun the same command: existing completed chunks are skipped and the first missing chunk is retried.

When every intended chunk is present, combine with the existing six-series snapshot into a temporary candidate:

```bash
python -m agent.macro.ingest.checkpoint assemble \
  --checkpoint-dir /tmp/macro-vintage-checkpoints \
  --base-snapshot data/macro --output /tmp/macro-expanded-candidate \
  --series-coverage DGS5:2006-01-01:2026-12-01 \
  --series-coverage DFII10:2006-01-01:2026-12-01 \
  --series-coverage T10YIE:2014-01-01:2026-12-01 \
  --series-coverage SOFR:2019-01-01:2026-12-01
```

Assembly checks every declared series/window against its metadata and refuses missing or unexpected windows. It writes to a separate candidate directory and records the per-series vintage bounds in the manifest. Review candidate coverage, uniqueness, release dates, vintage intervals, and point-in-time queries before copying it into the repository. The checkpoint command prints each window, so a slow/failing window is visible and can be retried without re-fetching completed chunks.

### Observed historical coverage (2026-12-01)

Checkpoint files are currently in `/tmp/macro-vintage-checkpoints` and have not been merged into `data/macro`:

| Series | Completed vintage windows | Result |
| --- | --- | --- |
| `DGS5` | 2006–2026 (21 annual chunks) | Full requested history checkpointed |
| `DFII10` | 2006–2026 (21 annual chunks) | Full requested history checkpointed |
| `T10YIE` | 2014–2026 (13 annual chunks) | The 2013 window returned HTTP 400: series does not exist in ALFRED for that historical window |
| `SOFR` | 2019–2026 (8 annual chunks) | The 2018 window returned the same ALFRED availability error; SOFR observations before 2018 also predate the series |

These boundaries are about point-in-time vintage history. Cheryl approved limiting point-in-time claims to the listed periods. Do not fill the older gaps with current-vintage values or assign fabricated release dates. Re-run the same `fetch` command when resuming; it will skip each saved year. The candidate snapshot is assembled separately from the checked-in data and carries these per-series boundaries in its manifest.

### Candidate verification run (2026-12-01)

The candidate was assembled at `/tmp/macro-expanded-candidate` (38,495 rows, 10 series) and passed integrity checks for duplicate series/date/vintage keys, observation-date consistency, release-date consistency, and valid real-time intervals. Direct historical probes returned no point-in-time data for T10YIE on 2013-12-31 and SOFR on 2018-12-31, while returning data within their declared windows. The central pipeline and standalone Macro LangGraph were then invoked against this candidate using the real Macro tools and scripted coordinator/model responses:

- SOFR on 2022-12-30: 4.30%, observation 2022-12-29, released 2022-12-30.
- DGS5 change from 2021-12-31 to 2022-12-30: +2.68 percentage points.
- On 2024-06-28: DFII10 2.03%; T10YIE 2.28%.
- Earlier T10YIE/SOFR dates returned typed `macro_series` gaps with the coverage boundary.
- The standalone Macro graph returned SOFR 4.03% for observation 2026-11-30, released 2026-12-01.

The live OpenAI key check returned false, so this verifies LangGraph wiring, snapshot reads, tool execution, citations, and typed gaps without testing live natural-language routing. `pytest tests/macro tests/graph/test_macro_graph.py -q` passed (47 tests). The candidate is still separate from `data/macro`; do not replace the checked-in snapshot until the team chooses to promote it.

## Known boundary

The current Quant `stress_test` supports shocks to a priced ticker factor. It does not regress security returns on yield changes and cannot translate basis points into an equity/portfolio return. Adding Macro series does not implement that Quant capability. Treat yield-shock sensitivity as a separate follow-on design and implementation.
