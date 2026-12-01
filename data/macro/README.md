# Macro snapshot

Request a free key from
<https://fred.stlouisfed.org/docs/api/api_key.html>, put it in the repository's
ignored `.env`, and build the public snapshot:

```bash
cp .env.example .env  # only if .env does not already exist
# Edit .env and set: FRED_API_KEY=your-key-here
python -m agent.macro.ingest --transport api --start 2006-01-01
```

Do not put the real key in `.env.example` or commit `.env`. With
`--transport auto` (the default), the ingest job uses the official API when a
key is present and the no-key graph CSV endpoint otherwise. Use
`--transport api` during setup so a missing key fails immediately with a clear
message.

This writes `observations.parquet` and `manifest.json`. The answering agent
reads those files only; it never calls FRED during a question. Tests use a
small generated fixture when a live snapshot has not been built.

With the API transport, each row is a point-in-time vintage with
`observation_date`, `release_date`, `retrieved_at`, `realtime_start`,
`realtime_end`, and `availability_source`. `release_date` is the first day the
stored value was available and the real-time interval identifies when that
vintage was current. A query with `as_of=YYYY-MM-DD` keeps only observations
released by that date and chooses the vintage whose interval contains it.
This prevents revised CPI, GDP, or labor data from leaking into a historical
answer.

The CSV fallback cannot reconstruct historical vintage intervals. Rows from
that transport are conservatively marked as available on the retrieval date.
Use `--transport api` for a production point-in-time snapshot.

Approved series are `DFF`, `DGS2`, `DGS5`, `DGS10`, `SOFR`, `DFII10`,
`T10YIE`, `CPIAUCSL`, `GDPC1`, and `UNRATE`. They retain their daily, monthly,
or quarterly native frequency. `T10YIE` is market-implied inflation
compensation, not a guaranteed forecast.

### Resumable historical API ingestion

For large point-in-time backfills, fetch one series at a time in bounded vintage
date windows. Each completed window is checkpointed; rerunning the same command
skips saved windows and retries the first missing one. Keep the full observation
date range in each request so later revisions to earlier observations are
included:

```bash
python -m agent.macro.ingest.checkpoint fetch \
  --series DGS5 --observation-start 2006-01-01 \
  --observation-end 2026-12-01 --vintage-start 2006-01-01 \
  --vintage-end 2026-12-01 --chunk-months 12 \
  --vintage-batch-size 100 --checkpoint-dir /tmp/macro-vintage-checkpoints
```

Use `--vintage-batch-size 25` or lower on a slow connection. The historical
catalog backfill has point-in-time vintage coverage from 2006 for DGS5 and
DFII10, from 2014 for T10YIE, and from 2019 for SOFR. These per-series vintage
coverage boundaries are explicit; do not claim point-in-time support before
them or fill gaps with current values. To assemble, declare the intended
contiguous coverage for every added series. Assembly refuses missing or
unexpected checkpoint windows and records the declared ranges in the manifest:

```bash
python -m agent.macro.ingest.checkpoint assemble \
  --checkpoint-dir /tmp/macro-vintage-checkpoints \
  --base-snapshot data/macro --output /tmp/macro-expanded-candidate \
  --series-coverage DGS5:2006-01-01:2026-12-01 \
  --series-coverage DFII10:2006-01-01:2026-12-01 \
  --series-coverage T10YIE:2014-01-01:2026-12-01 \
  --series-coverage SOFR:2019-01-01:2026-12-01
```

The candidate output is separate from the checked-in snapshot. Validate it
before replacing repository data.
