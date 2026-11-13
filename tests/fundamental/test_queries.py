"""The fundamental rows in tests/queries.yaml, checked through the tools.

The other rows are named in that file and are not run here.
No chat model is loaded.
"""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from agent.contract import Gap, Request
from agent.fundamental.handle import handle
from agent.fundamental.schema import FACT_COLUMNS, FILING_COLUMNS
from agent.fundamental.store.snapshot import snapshot_dir, write_snapshot
from agent.fundamental.tools.compute_ratios import compute_ratios
from agent.fundamental.tools.get_financials import get_financials
from agent.fundamental.tools.search_filings import search_filings
from agent.loop import ModelTurn, ScriptedModel, ToolCall

QUERIES = Path(__file__).resolve().parents[1] / "queries.yaml"
AS_OF = "2026-11-10"


def test_fundamental_rows_match_the_tools(tmp_path: Path):
    for row in _rows():
        if not row["run"]:
            continue
        if row["tool"] == "get_financials":
            _financials(row, tmp_path)
        elif row["tool"] == "compute_ratios":
            _margin(row)
        elif row["tool"] == "search_filings":
            _china(row)
        else:
            raise AssertionError(f"unexpected tool: {row['tool']}")


def test_snapshot_rows_run_through_handle_with_a_scripted_model(tmp_path: Path):
    rows = {row["id"]: row for row in _rows()}
    revenue = _through(rows["apple-revenue"])
    assert _only(revenue.rows, "revenue")["value"] == 478834000000
    assert _only(revenue.rows, "revenue")["tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert {citation.id for citation in revenue.citations} == {"0000320193-26-000026"}

    margin = _through(rows["apple-gross-margin"])
    ratio = next(row for row in margin.rows if row.get("ratio") == "gross_margin")
    assert ratio["value"] == pytest.approx((478834000000 - 245232000000) / 478834000000)
    assert {citation.id for citation in margin.citations} == {"0000320193-26-000026"}

    china = _through(rows["apple-china"])
    assert china.rows == ()
    assert any("China" in passage["text"] for passage in china.passages)
    assert {citation.id for citation in china.citations} == {"0000320193-26-000026"}

    multiple = _through(rows["apple-pe"])
    assert multiple.gaps == (Gap("price", "AAPL"),)
    assert any(row.get("concept") == "eps_diluted" and row["found"] for row in multiple.rows)
    assert all(row.get("ratio") != "p/e" for row in multiple.rows)
    assert {citation.id for citation in multiple.citations} == {"0000320193-26-000026"}

    missing = _through(rows["apple-revenue-missing"], tmp_path)
    assert missing.rows
    assert not missing.rows[0]["found"]
    assert missing.citations == ()
    assert "478834000000 [unverified]" in missing.text


def test_rows_this_package_does_not_run_are_still_listed():
    rows = {row["id"]: row for row in _rows()}
    assert rows["apple-sharpe"]["subagents"] == ["quant"]
    assert rows["ten-year-yield"]["subagents"] == ["macro"]
    assert rows["duration"]["explanation"] is True
    assert rows["duration"]["subagents"] == []
    assert rows["pasta"]["refused"] is True
    assert rows["pasta"]["subagents"] == []
    exxon = rows["exxon-revenue-and-oil"]
    assert exxon["run"] is True
    assert exxon["subagents"] == ["fundamental", "quant"]
    assert exxon["expect"]["gaps"] == [{"kind": "price", "name": "oil"}]
    assert exxon["expect"]["value"] == 332238000000
    assert exxon["expect"]["accession"] == "0000034088-26-000045"
    assert [row["id"] for row in _rows() if row["run"]] == [
        "apple-revenue",
        "apple-gross-margin",
        "apple-china",
        "apple-pe",
        "apple-revenue-missing",
        "exxon-revenue-and-oil",
    ]


def _financials(row: dict, tmp_path: Path) -> None:
    snapshot = _no_revenue_snapshot(tmp_path) if row.get("snapshot") == "no-revenue" else None
    if snapshot is not None:
        assert Path(snapshot) != snapshot_dir()
    frame = get_financials(
        row["tickers"][0],
        row["statement"],
        row["period"],
        as_of=row["as_of"],
        snapshot=snapshot,
    )
    line = frame.loc[frame["concept"] == row["concept"]].iloc[0]
    expect = row["expect"]
    assert bool(line["found"]) is expect["found"]
    if not expect["found"]:
        assert pd.isna(line["value"])
        return
    if "value" in expect:
        assert line["value"] == expect["value"]
    assert line["accession"] == expect["accession"]
    assert line["period_end"] == expect["period_end"]
    if "tag" in expect:
        assert line["tag"] == expect["tag"]
    if expect.get("no_multiple"):
        assert expect["gaps"] == [{"kind": "price", "name": "AAPL"}]
        with pytest.raises(ValueError, match="cannot compute"):
            compute_ratios(row["tickers"][0], row["period"], ratio="P/E", as_of=row["as_of"])


def _margin(row: dict) -> None:
    expect = row["expect"]
    income = get_financials(
        row["tickers"][0], "income", row["period"], as_of=row["as_of"]
    )
    for concept in ("revenue", "cost_of_revenue"):
        line = income.loc[income["concept"] == concept].iloc[0]
        assert line["value"] == expect[concept]
        assert line["accession"] == expect["accession"]
        assert line["period_end"] == expect["period_end"]
    ratio = compute_ratios(
        row["tickers"][0], row["period"], ratio=row["ratio"], as_of=row["as_of"]
    ).iloc[0]
    expected = (expect["revenue"] - expect["cost_of_revenue"]) / expect["revenue"]
    assert bool(ratio["found"]) is True
    assert ratio["value"] == pytest.approx(expected)
    assert ratio["period_end"] == expect["period_end"]


def _china(row: dict) -> None:
    hits = search_filings(row["tickers"], row["query"], as_of=row["as_of"])
    expect = row["expect"]
    assert not hits.empty
    assert set(hits["ticker"]) == set(row["tickers"])
    assert set(hits["accession"]) == {expect["accession"]}
    assert expect["text_contains"] in " ".join(hits["text"])
    assert expect["absent_accession"] not in set(hits["accession"])


def _no_revenue_snapshot(tmp_path: Path) -> Path:
    directory = tmp_path / "no-revenue"
    filings = pd.DataFrame(
        [
            {
                "cik": "0000320193",
                "ticker": "AAPL",
                "form": "10-K",
                "filing_date": "2026-11-03",
                "period_of_report": "2026-09-26",
                "fiscal_year": 2026,
                "fiscal_period": "FY",
                "accession": "0000320193-26-000026",
                "primary_document_url": "https://example.test/aapl.htm",
            }
        ]
    )
    facts = pd.DataFrame(
        [
            {
                "cik": "0000320193",
                "accession": "0000320193-26-000026",
                "form": "10-K",
                "filed": "2026-11-03",
                "concept": "net_income",
                "tag": "NetIncomeLoss",
                "taxonomy": "us-gaap",
                "unit": "USD",
                "value": 132175000000,
                "period_start": "2025-09-28",
                "period_end": "2026-09-26",
                "frame": None,
            }
        ]
    )
    write_snapshot(
        directory,
        filings.astype({column: "string" for column in FILING_COLUMNS if column != "fiscal_year"}),
        facts,
        {"extraction_date": AS_OF, "tickers": ["AAPL"]},
    )
    stored = pd.read_parquet(directory / "facts.parquet")
    assert list(stored["tag"]) == ["NetIncomeLoss"]
    assert set(FILING_COLUMNS).issubset(pd.read_parquet(directory / "filings.parquet").columns)
    assert set(FACT_COLUMNS).issubset(stored.columns)
    return directory


def _through(row: dict, tmp_path: Path | None = None):
    snapshot = _no_revenue_snapshot(tmp_path) if row.get("snapshot") == "no-revenue" else None
    return handle(
        Request(row["question"], tuple(row["tickers"]), row["as_of"]),
        snapshot=snapshot,
        model=_model(row["id"]),
    )


def _model(row_id: str) -> ScriptedModel:
    calls = {
        "apple-revenue": [("get_financials", {"ticker": "AAPL", "statement": "income", "period": "latest-annual", "concept": "revenue"})],
        "apple-gross-margin": [
            ("get_financials", {"ticker": "AAPL", "statement": "income", "period": "latest-annual", "concept": "revenue"}),
            ("get_financials", {"ticker": "AAPL", "statement": "income", "period": "latest-annual", "concept": "cost_of_revenue"}),
            ("compute_ratios", {"ticker": "AAPL", "period": "latest-annual", "ratio": "gross_margin"}),
        ],
        "apple-china": [("search_filings", {"tickers": "AAPL", "query": "China"})],
        "apple-pe": [
            ("get_financials", {"ticker": "AAPL", "statement": "income", "period": "latest-annual", "concept": "eps_diluted"}),
            ("report_gap", {"kind": "price", "name": "AAPL"}),
        ],
        "apple-revenue-missing": [
            ("get_financials", {"ticker": "AAPL", "statement": "income", "period": "latest-annual", "concept": "revenue"}),
        ],
    }[row_id]
    turns = [ModelTurn(tool_calls=(ToolCall(name, arguments),)) for name, arguments in calls]
    text = "Revenue is 478834000000." if row_id == "apple-revenue-missing" else ""
    turns.append(ModelTurn(text=text))
    return ScriptedModel(turns)


def _only(rows, concept: str) -> dict:
    matches = [row for row in rows if row.get("concept") == concept]
    assert len(matches) == 1
    return matches[0]


def _rows() -> list[dict]:
    loaded = yaml.safe_load(QUERIES.read_text())
    assert [row["as_of"] for row in loaded] == [AS_OF] * len(loaded)
    return loaded
