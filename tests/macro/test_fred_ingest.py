"""FRED API and CSV transports are tested without network calls or secrets."""

import json

import pandas as pd
import pytest

from agent.macro.ingest import sources
from agent.macro.catalog import SERIES, normalize_series


@pytest.mark.parametrize(
    "series_id,alias,factor",
    [
        ("SOFR", "sofr", "rates"),
        ("DGS5", "5y treasury", "yield_curve"),
        ("DFII10", "10-year real yield", "real_rates"),
        ("T10YIE", "10y breakeven", "inflation_expectations"),
    ],
)
def test_new_catalog_series_metadata_and_aliases(series_id, alias, factor):
    assert normalize_series(series_id.lower()) == series_id
    assert normalize_series(alias) == series_id
    assert SERIES[series_id]["factor"] == factor
    assert SERIES[series_id]["frequency"] == "daily"
    assert SERIES[series_id]["units"] == "percent"


@pytest.mark.parametrize("series_id", ["SOFR", "DGS5", "DFII10", "T10YIE"])
def test_new_series_use_generic_point_in_time_api_ingestion(monkeypatch, series_id):
    def fake_read(request, timeout, label, attempts=3):
        if label.startswith("FRED vintage dates"):
            return json.dumps({"vintage_dates": ["2024-01-03"]})
        return json.dumps({
            "observations": [
                {"date": "2024-01-02", f"{series_id}_20240103": "4.25"}
            ]
        })

    monkeypatch.setattr(sources, "_read", fake_read)
    frame = sources.fetch_fred(
        [series_id], "2024-01-01", "2024-01-31",
        transport="api", api_key="test-key",
    )
    assert frame["series"].tolist() == [series_id]
    assert frame["value"].tolist() == [4.25]
    assert frame.iloc[0]["release_date"].strftime("%Y-%m-%d") == "2024-01-03"
    assert frame.iloc[0]["availability_source"] == "FRED/ALFRED vintage interval"


def test_api_transport_parses_observations_and_drops_missing_values(monkeypatch):
    seen = {}
    observations = {
        "observations": [
            {"date": "2024-01-01", "DFF_20240102": "5.33"},
            {"date": "2024-01-02", "DFF_20240103": "."},
            {"date": "2024-01-03", "DFF_20240104": "5.34"},
        ]
    }

    def fake_read(request, timeout, label, attempts=3):
        seen.setdefault("urls", []).append(request.full_url)
        seen.setdefault("labels", []).append(label)
        if label.startswith("FRED vintage dates"):
            return json.dumps({"vintage_dates": ["2024-01-02", "2024-01-03", "2024-01-04"]})
        return json.dumps(observations)

    monkeypatch.setattr(sources, "_read", fake_read)
    frame = sources.fetch_fred(
        ["DFF"],
        "2024-01-01",
        "2024-01-31",
        transport="api",
        api_key="a" * 32,
    )
    assert list(frame["value"]) == [5.33, 5.34]
    assert list(frame["date"].dt.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-03"]
    assert set(frame["source"]) == {"FRED API"}
    assert list(frame["release_date"].dt.strftime("%Y-%m-%d")) == ["2024-01-02", "2024-01-04"]
    assert set(frame["availability_source"]) == {"FRED/ALFRED vintage interval"}
    assert all("series_id=DFF" in url for url in seen["urls"])
    assert "realtime_start=2024-01-01" in seen["urls"][0]
    assert "realtime_end=2024-01-31" in seen["urls"][0]
    assert "output_type=3" in seen["urls"][1]
    assert all("api_key=" in url for url in seen["urls"])
    assert seen["labels"] == ["FRED vintage dates DFF", "FRED vintage observations DFF"]
    assert "a" * 32 not in frame.to_json(date_format="iso")


def test_csv_transport_remains_available_without_a_key(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    monkeypatch.setattr(
        sources,
        "_read",
        lambda *args, **kwargs: "observation_date,DGS10\n2024-01-02,4.01\n2024-01-03,.\n",
    )
    frame = sources.fetch_fred(
        ["DGS10"], "2024-01-01", transport="csv", api_key=""
    )
    assert len(frame) == 1
    assert frame.iloc[0]["value"] == pytest.approx(4.01)
    assert frame.iloc[0]["source"] == "FRED graph CSV"


def test_auto_prefers_api_when_key_is_in_the_environment(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "b" * 32)
    calls = []

    def fake_api(series, start, end, key, timeout, *, vintage_batch_size):
        calls.append(("api", key))
        return pd.DataFrame(
            {
                "date": pd.to_datetime(["2024-01-01"]), "value": [5.0],
                "realtime_start": pd.to_datetime(["2024-01-02"]),
                "realtime_end": pd.to_datetime([end]),
            }
        )

    def fake_csv(*args):
        calls.append(("csv", None))
        return pd.DataFrame({"date": ["2024-01-01"], "value": [5.0]})

    monkeypatch.setattr(sources, "_fetch_api", fake_api)
    monkeypatch.setattr(sources, "_fetch_csv", fake_csv)
    frame = sources.fetch_fred(["DFF"], "2024-01-01", transport="auto")
    assert calls == [("api", "b" * 32)]
    assert frame.iloc[0]["source"] == "FRED API"


def test_api_uses_configured_vintage_batch_size(monkeypatch):
    requested_batches = []
    vintages = [f"2024-01-{day:02d}" for day in range(1, 6)]

    monkeypatch.setattr(sources, "_fetch_vintage_dates", lambda *args: vintages)

    def fake_batch(series, start, end, batch, key, timeout):
        requested_batches.append(list(batch))
        return [
            {"date": "2024-01-01", "value": 4.0, "realtime_start": vintage}
            for vintage in batch
        ]

    monkeypatch.setattr(sources, "_fetch_vintage_batch", fake_batch)
    result = sources._fetch_api(
        "DGS5", "2024-01-01", "2024-01-31", "test-key", 1,
        vintage_batch_size=2,
    )

    assert [len(batch) for batch in requested_batches] == [2, 2, 1]
    assert len(result) == 5


def test_api_transport_explains_a_missing_key(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FRED_API_KEY is required"):
        sources.fetch_fred(
            ["DFF"], "2024-01-01", transport="api", api_key=""
        )


def test_key_can_be_loaded_from_ignored_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text('OPENAI_API_KEY=not-used\nFRED_API_KEY="secret-key"\n')
    assert sources.load_fred_api_key(env) == "secret-key"
