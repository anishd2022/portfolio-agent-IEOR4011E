"""FRED API and CSV transports are tested without network calls or secrets."""

import json

import pandas as pd
import pytest

from agent.macro.ingest import sources


def test_api_transport_parses_observations_and_drops_missing_values(monkeypatch):
    seen = {}
    payload = {
        "observations": [
            {"date": "2024-01-01", "value": "5.33"},
            {"date": "2024-01-02", "value": "."},
            {"date": "2024-01-03", "value": "5.34"},
        ]
    }

    def fake_read(request, timeout, label, attempts=3):
        seen["url"] = request.full_url
        seen["label"] = label
        return json.dumps(payload)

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
    assert "series_id=DFF" in seen["url"]
    assert "api_key=" in seen["url"]
    assert seen["label"] == "FRED API series DFF"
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

    def fake_api(series, start, end, key, timeout):
        calls.append(("api", key))
        return pd.DataFrame({"date": ["2024-01-01"], "value": [5.0]})

    def fake_csv(*args):
        calls.append(("csv", None))
        return pd.DataFrame({"date": ["2024-01-01"], "value": [5.0]})

    monkeypatch.setattr(sources, "_fetch_api", fake_api)
    monkeypatch.setattr(sources, "_fetch_csv", fake_csv)
    frame = sources.fetch_fred(["DFF"], "2024-01-01", transport="auto")
    assert calls == [("api", "b" * 32)]
    assert frame.iloc[0]["source"] == "FRED API"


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
