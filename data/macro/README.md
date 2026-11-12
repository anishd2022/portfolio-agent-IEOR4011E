# Macro snapshot

Build the public FRED snapshot from the repository root:

```bash
python -m agent.macro.ingest --start 2006-01-01
```

This writes `observations.parquet` and `manifest.json`. The answering agent
reads those files only; it never calls FRED during a question. Tests use a
small generated fixture when a live snapshot has not been built.

Approved series are `DFF`, `DGS2`, `DGS10`, `CPIAUCSL`, `GDPC1`, and `UNRATE`.
They retain their daily, monthly, or quarterly native frequency.
