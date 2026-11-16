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

Approved series are `DFF`, `DGS2`, `DGS10`, `CPIAUCSL`, `GDPC1`, and `UNRATE`.
They retain their daily, monthly, or quarterly native frequency.
