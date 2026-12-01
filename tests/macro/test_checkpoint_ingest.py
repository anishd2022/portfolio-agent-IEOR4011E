"""Checkpointed Macro ingestion planning and resume behavior."""

from types import SimpleNamespace

import pandas as pd
import json

from agent.macro.ingest import checkpoint


def test_chunk_ranges_cover_requested_period_backwards_without_gaps():
    ranges = checkpoint._chunk_ranges("2025-01-01", "2026-02-15", 6)
    assert ranges == [
        ("2026-01-01", "2026-02-15"),
        ("2025-07-01", "2025-12-31"),
        ("2025-01-01", "2025-06-30"),
    ]
    assert ranges[0][1] == "2026-02-15"
    assert ranges[-1][0] == "2025-01-01"


def test_fetch_skips_existing_atomic_checkpoint(monkeypatch, tmp_path):
    root = tmp_path / "checkpoints" / "SOFR"
    root.mkdir(parents=True)
    key = "SOFR_2025-01-01_2025-12-31"
    (root / f"{key}.parquet").touch()
    (root / f"{key}.json").write_text("{}")
    monkeypatch.setattr(checkpoint, "load_fred_api_key", lambda: "test-key")

    def should_not_fetch(*args, **kwargs):
        raise AssertionError("existing checkpoint should be reused")

    monkeypatch.setattr(checkpoint, "fetch_fred_vintage_window", should_not_fetch)
    args = SimpleNamespace(
        series="SOFR", checkpoint_dir=tmp_path / "checkpoints",
        vintage_start="2025-01-01", vintage_end="2025-12-31", chunk_months=12,
        observation_start="2006-01-01", observation_end="2026-12-01",
        timeout=1, vintage_batch_size=25,
    )
    checkpoint._fetch_chunks(args)


def test_assembly_rebuilds_cross_chunk_vintage_end_dates(tmp_path):
    checkpoint_dir = tmp_path / "checkpoints"
    series_dir = checkpoint_dir / "DGS5"
    series_dir.mkdir(parents=True)
    first = pd.DataFrame({
        "date": pd.to_datetime(["2025-01-02"]), "value": [4.0],
        "realtime_start": pd.to_datetime(["2025-01-03"]),
        "realtime_end": pd.to_datetime(["2025-06-30"]),
    })
    second = pd.DataFrame({
        "date": pd.to_datetime(["2025-01-02"]), "value": [4.2],
        "realtime_start": pd.to_datetime(["2025-07-01"]),
        "realtime_end": pd.to_datetime(["2025-12-31"]),
    })
    chunks = [
        ("DGS5_2025-01-01_2025-06-30", first, "2025-01-01", "2025-06-30"),
        ("DGS5_2025-07-01_2025-12-31", second, "2025-07-01", "2025-12-31"),
    ]
    for stem, frame, start, end in chunks:
        frame.to_parquet(series_dir / f"{stem}.parquet", index=False)
        (series_dir / f"{stem}.json").write_text(json.dumps({
            "series": "DGS5", "vintage_start": start, "vintage_end": end,
        }))

    args = SimpleNamespace(
        base_snapshot=None, checkpoint_dir=checkpoint_dir,
        output=tmp_path / "assembled", as_of="2025-12-31",
        series_coverage=["DGS5:2025-01-01:2025-12-31"], chunk_months=6,
    )
    checkpoint._assemble(args)
    result = pd.read_parquet(tmp_path / "assembled" / "observations.parquet")
    assert result["realtime_end"].dt.strftime("%Y-%m-%d").tolist() == [
        "2025-06-30", "2025-12-31"
    ]
    manifest = checkpoint.read_manifest(tmp_path / "assembled")
    assert manifest["point_in_time"]["series_coverage"]["DGS5"] == {
        "vintage_start": "2025-01-01", "vintage_end": "2025-12-31",
    }


def test_assembly_rejects_missing_declared_window(tmp_path):
    series_dir = tmp_path / "checkpoints" / "SOFR"
    series_dir.mkdir(parents=True)
    args = SimpleNamespace(
        base_snapshot=None, checkpoint_dir=tmp_path / "checkpoints",
        output=tmp_path / "assembled", as_of="2025-12-31",
        series_coverage=["SOFR:2025-01-01:2025-12-31"], chunk_months=12,
    )
    try:
        checkpoint._assemble(args)
    except RuntimeError as exc:
        assert "SOFR missing vintage windows" in str(exc)
    else:
        raise AssertionError("assembly must reject incomplete declared coverage")
