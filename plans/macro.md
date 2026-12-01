# Macro agent

Implemented 12 Nov 2026. The architecture boundary remains in
[master.md](master.md).

Macro owns public economy series: interest rates, the Treasury curve,
inflation, real growth, and unemployment. It does not read filings, price a
security, or calculate portfolio risk. It never calls Fundamental or Quant;
missing work returns as a typed gap to the coordinator.

## Approved FRED catalog

| Topic | Series | Native frequency | Units |
| --- | --- | --- | --- |
| Effective Fed funds | `DFF` | Daily | Percent |
| 2-year Treasury | `DGS2` | Daily | Percent |
| 10-year Treasury | `DGS10` | Daily | Percent |
| 5-year Treasury | `DGS5` | Daily | Percent |
| Secured Overnight Financing Rate | `SOFR` | Daily | Percent |
| 10-year real Treasury yield | `DFII10` | Daily | Percent |
| 10-year breakeven inflation | `T10YIE` | Daily | Percent |
| CPI | `CPIAUCSL` | Monthly | Index, 1982–1984 = 100 |
| Real GDP | `GDPC1` | Quarterly | Billions of chained 2017 dollars, SAAR |
| Unemployment | `UNRATE` | Monthly | Percent |

`DFF` is used instead of monthly `FEDFUNDS` so Fed-policy event questions can
use daily observations. `GDPC1` is real rather than nominal GDP. The canonical
curve is `DGS10 - DGS2`. `T10YIE` is market-implied inflation compensation and
must not be described as a guaranteed inflation forecast.

## Snapshot

`python -m agent.macro.ingest` retrieves public FRED data and writes:

- `data/macro/observations.parquet`: long, one series/date observation per row;
- `data/macro/manifest.json`: extraction date, requested coverage, source, and
  coverage by series.

The answering tools read only that snapshot. They never call FRED. Native
frequencies remain sparse; monthly and quarterly releases are not forward-filled
to daily dates. Every tool applies `Request.as_of` to both the observation date
and its ALFRED vintage interval. The schema records `release_date`,
`retrieved_at`, `realtime_start`, `realtime_end`, and `availability_source`, so
historical questions cannot see revisions published after their cut-off.

The default `auto` transport uses FRED's official JSON API when
`FRED_API_KEY` is present in the environment or ignored `.env`, and falls back
to the public graph CSV endpoint when no key is configured. `--transport api`
is recommended for a deterministic setup check. The key is never written to
rows, manifests, logs, or committed files.

## Tools

- `get_macro_observation`: latest release on or before a requested date;
- `macro_change`: absolute, percent, year-over-year, or quarterly-annualized
  change using source observations;
- `treasury_curve`: latest 10y-minus-2y spread and its change over a period;
- `report_gap`: typed `price`, `macro_series`, `portfolio_math`, `filing`, or
  `user_input` hole.

Every numeric row contains a formatted display value, units, dates, formula,
snapshot ID, and the exact series/date points used. `handle()` converts those
points into the shared `Citation` schema with IDs such as
`DGS10@2026-11-10`. The shared loop removes a number from model text when it
does not appear in a tool return.

## Coordinator boundary

The coordinator passes the shared `Request(question, tickers, as_of)` and calls
`agent.macro.handle.handle`. The subagent's model chooses Macro tools. Security
tickers are context only. For a rate-shock portfolio question, Macro can return
the observed rate or curve rows and a `portfolio_math` gap; the coordinator
routes the missing calculation to Quant. Macro never calls Quant itself.

`agent/graph/macro_graph.py` is the Macro-only LangGraph Studio wrapper. It
matches the existing Fundamental and Quant wrappers. The central pipeline does
not use a second Macro coordinator or a duplicate state: it continues to use
the shared `PipelineState` and `make_agent_node("macro", handle)`.

## Tests

`tests/macro/` builds a deterministic mixed-frequency fixture. It independently
checks levels, CPI YoY, real-GDP QoQ annualized growth, unemployment percentage-
point changes, the Treasury curve, `as_of`, exact citations, typed gaps, and the
unknown-number guard. `tests/queries.yaml` contains the shared Macro evaluation
rows. The real-snapshot query test skips until `python -m agent.macro.ingest`
has written `data/macro/observations.parquet`.

## Known deployment item

The public graph CSV endpoint timed out from Cheryl's current network on 12
Nov 2026 after three bounded attempts. Official keyed-API ingestion is now the
preferred route. If both official endpoints time out, switch networks or build
and commit the public snapshot from a teammate's reachable environment.
