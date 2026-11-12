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

Approved series are `DFF`, `DGS2`, `DGS10`, `CPIAUCSL`, `GDPC1`, and `UNRATE`.
They retain their daily, monthly, or quarterly native frequency.
