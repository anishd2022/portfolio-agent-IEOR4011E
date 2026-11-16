"""Macro snapshot schema and duplicate guards."""

import pytest

from agent.macro.store.snapshot import OBSERVATION_COLUMNS, read_manifest, read_observations, write_snapshot


def test_snapshot_round_trip_has_native_metadata(macro_snapshot):
    frame = read_observations(macro_snapshot)
    assert tuple(frame.columns) == OBSERVATION_COLUMNS
    assert set(frame["frequency"]) == {"daily", "monthly", "quarterly"}
    assert frame[["observation_date", "release_date", "retrieved_at", "realtime_start", "realtime_end"]].notna().all().all()
    assert read_manifest(macro_snapshot)["extraction_date"] == "2025-01-02"


def test_duplicate_series_date_is_rejected(tmp_path, macro_snapshot):
    frame = read_observations(macro_snapshot)
    duplicated = frame.iloc[[0, 0]].copy()
    with pytest.raises(ValueError, match="duplicate"):
        write_snapshot(tmp_path, duplicated, {})

