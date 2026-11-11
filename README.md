# Financial agent

Course project for IEOR 4011. A finance question is routed to one or more subagents. Fundamental reads company filings. Quant owns prices. Macro owns economy series. A validator writes the answer the user sees. The architecture is in [plans/master.md](plans/master.md).

Fundamental is the part that exists today. It answers from a local SEC snapshot for a 20-company pilot: statement lines, accounting ratios, and short passages from the 10-K. Quant, Macro, the coordinator, and the validator are not built yet.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Put an OpenAI key in `.env` as `OPENAI_API_KEY`. That file is gitignored. A live question needs the key. The tests do not.

Downloading filings also needs a name and email in `EDGAR_IDENTITY`. The SEC does not use an API key.

## Tests

```bash
pytest
```

The tests read the snapshot in `data/` and do not call the SEC or OpenAI.

## Layout

- `agent/fundamental/` reads the snapshot and answers a filing question.
- `agent/loop.py` is the tool-calling loop the subagents share.
- `data/universe.parquet` is the instrument list. `data/fundamentals/` is the filing snapshot.
- `tests/queries.yaml` is the shared query list.
- `plans/` is the build plan. `resources/` holds the course handouts.
