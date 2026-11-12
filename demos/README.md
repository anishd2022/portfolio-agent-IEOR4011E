# Demos

## Macro Agent

Run the complete Macro `handle(Request) -> Result` path with a deterministic,
clearly labelled synthetic fixture:

```bash
python demos/macro_demo.py
```

This needs no network and no OpenAI key. It demonstrates:

- point-in-time 10-year Treasury retrieval;
- 10y-minus-2y curve calculation;
- CPI year-over-year change;
- real-GDP quarter-over-quarter annualized growth;
- exact FRED-style citations;
- removal of an invented number from model text;
- a typed `portfolio_math` handoff to Quant.

The values are synthetic and are printed with a prominent warning. After the
public snapshot has been ingested, run the identical agent path on real FRED
data:

```bash
python -m agent.macro.ingest --transport api --start 2006-01-01
python demos/macro_demo.py --snapshot data/macro
```

The ingest command reads `FRED_API_KEY` from the repository's ignored `.env`.

