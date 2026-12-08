"""Refresh and archive the saved market-data panel on the first load each date.

The agents continue to read local Quant and Macro snapshots. Refreshing happens
when the demo first loads for a calendar date, not inside an agent or for each
as-of question. Every successful refresh is recorded in an append-only SQLite
database. The Parquet snapshots remain the agent-compatible working view.
As-of dates are then applied locally by the agent tools.
"""

from __future__ import annotations

from datetime import date
import os
import json
import hashlib
import math
import sqlite3
from pathlib import Path
import shutil

import pandas as pd

PRICE_HISTORY_START = "2006-01-01"
FRED_VINTAGE_BATCH_SIZE = 5


def refresh_data_panel(today: str | None = None) -> dict:
    """Refresh prices and currently-ingested FRED series for the given run date.

    Failure in one source leaves its existing snapshot in place and is reported
    in the returned status. This lets the app keep running with the last saved
    data while making stale coverage visible.
    """
    run_date = today or date.today().isoformat()
    panel_root = _prepare_panel_root()
    database = _database_path(panel_root)
    # The graph and every tool resolve their local snapshot directories through
    # this process setting. They therefore read one refreshed panel for every
    # question, while the committed source snapshots remain untouched.
    os.environ["AGENT_DATA_PANEL_DIR"] = str(panel_root)
    status = {"run_date": run_date, "quant": None, "macro": None, "warnings": []}
    try:
        status["quant"] = _refresh_quant_panel()
    except Exception as error:  # noqa: BLE001 - show source failure, use saved panel
        status["warnings"].append(f"Market data refresh failed: {type(error).__name__}: {error}")
    try:
        status["macro"] = _refresh_macro_panel(run_date)
        from agent.macro.catalog import SERIES

        missing = sorted(set(SERIES) - set(status["macro"].get("series", [])))
        if missing:
            status["warnings"].append(
                "Historical data has not yet been loaded for these Macro series: "
                + ", ".join(missing)
                + ". They are not included in this panel refresh."
            )
    except Exception as error:  # noqa: BLE001 - show source failure, use saved panel
        status["warnings"].append(f"Macro data refresh failed: {type(error).__name__}: {error}")
    try:
        status["database"] = _archive_panel(database, panel_root)
        status["database"]["path"] = str(database.relative_to(panel_root.parent.parent))
    except Exception as error:  # noqa: BLE001 - keep app available if archival fails
        status["warnings"].append(f"Database archive failed: {type(error).__name__}: {error}")
    return status


def _database_path(panel_root: Path) -> Path:
    """Return the persistent append-only database path, creating its directory."""
    path = panel_root / "market_data.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _archive_panel(database: Path, panel_root: Path) -> dict:
    """Append observed snapshot versions; never update or delete archived rows."""
    from agent.macro.store.snapshot import read_observations
    from agent.quant.store.snapshot import read_prices

    recorded_at = pd.Timestamp.now(tz="UTC").isoformat()
    inserted = {"quant": 0, "macro": 0}
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS quant_price_versions (
                record_hash TEXT PRIMARY KEY,
                ticker TEXT NOT NULL,
                observation_date TEXT NOT NULL,
                close REAL NOT NULL,
                ret REAL,
                source TEXT,
                recorded_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_quant_observation
            ON quant_price_versions (ticker, observation_date, recorded_at)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS macro_observation_versions (
                record_hash TEXT PRIMARY KEY,
                series TEXT NOT NULL,
                observation_date TEXT NOT NULL,
                value REAL NOT NULL,
                release_date TEXT,
                realtime_start TEXT,
                realtime_end TEXT,
                retrieved_at TEXT,
                availability_source TEXT,
                source TEXT,
                name TEXT,
                frequency TEXT,
                units TEXT,
                recorded_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_macro_observation
            ON macro_observation_versions (series, observation_date, realtime_start)
        """)

        prices = read_prices(panel_root / "quant", from_database=False)
        for row in prices.itertuples(index=False):
            values = (
                str(row.ticker), pd.Timestamp(row.date).date().isoformat(),
                float(row.close), None if pd.isna(row.ret) else float(row.ret),
                str(row.source),
            )
            # Yahoo's adjusted price splice can differ at floating-point noise
            # levels after a refresh. Canonicalize the hash so such noise does
            # not create an apparent new version for every historical row.
            hash_values = (
                values[0], values[1], round(values[2], 8),
                None if values[3] is None else round(values[3], 10), values[4],
            )
            record_hash = _record_hash("quant", hash_values)
            cursor = connection.execute(
                """INSERT OR IGNORE INTO quant_price_versions
                   (record_hash, ticker, observation_date, close, ret, source, recorded_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (record_hash, *values, recorded_at),
            )
            inserted["quant"] += cursor.rowcount

        observations = read_observations(panel_root / "macro", from_database=False)
        for row in observations.itertuples(index=False):
            def day(value):
                return None if pd.isna(value) else pd.Timestamp(value).date().isoformat()

            retrieved = None if pd.isna(row.retrieved_at) else pd.Timestamp(row.retrieved_at).isoformat()
            values = (
                str(row.series), day(row.observation_date), float(row.value),
                day(row.release_date), day(row.realtime_start), day(row.realtime_end),
                retrieved, str(row.availability_source), str(row.source), str(row.name),
                str(row.frequency), str(row.units),
            )
            # Keep the first successful retrieval time for an unchanged vintage;
            # a genuinely revised value or availability interval gets a new row.
            record_hash = _record_hash("macro", values[:5] + values[7:])
            cursor = connection.execute(
                """INSERT OR IGNORE INTO macro_observation_versions
                   (record_hash, series, observation_date, value, release_date,
                    realtime_start, realtime_end, retrieved_at, availability_source,
                    source, name, frequency, units, recorded_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (record_hash, *values, recorded_at),
            )
            inserted["macro"] += cursor.rowcount

        totals = {
            "quant_records": connection.execute(
                "SELECT COUNT(*) FROM quant_price_versions"
            ).fetchone()[0],
            "macro_records": connection.execute(
                "SELECT COUNT(*) FROM macro_observation_versions"
            ).fetchone()[0],
        }
    return {**inserted, **totals}


def _record_hash(kind: str, values: tuple) -> str:
    payload = json.dumps([kind, *values], separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _prepare_panel_root() -> Path:
    repo_root = Path(__file__).resolve().parents[1]
    root = repo_root / "data" / "panel"
    root.mkdir(parents=True, exist_ok=True)
    for name in ("quant", "macro"):
        source = repo_root / "data" / name
        target = root / name
        required = ("manifest.json", "prices.parquet") if name == "quant" else (
            "manifest.json", "observations.parquet"
        )
        if not (source / "manifest.json").is_file():
            raise FileNotFoundError(f"saved {name} panel is missing: {source}")
        target.mkdir(parents=True, exist_ok=True)
        refresh_copy = not (target / "manifest.json").is_file()
        if not refresh_copy:
            source_manifest = json.loads((source / "manifest.json").read_text())
            target_manifest = json.loads((target / "manifest.json").read_text())
            refresh_copy = str(source_manifest.get("extraction_date", "")) > str(
                target_manifest.get("extraction_date", "")
            )
        for filename in required:
            source_file = source / filename
            if not source_file.is_file():
                raise FileNotFoundError(f"saved {name} panel is missing: {source_file}")
            if refresh_copy or not (target / filename).is_file():
                shutil.copy2(source_file, target / filename)
    return root


def _refresh_quant_panel() -> dict:
    from agent.quant.ingest.__main__ import _default_end, _yahoo_symbol
    from agent.quant.ingest.sources import fetch_yahoo
    from agent.quant.ingest.update import update_snapshot
    from agent.quant.store.snapshot import read_prices, snapshot_dir

    directory = snapshot_dir()
    report = update_snapshot(
        directory,
        start=PRICE_HISTORY_START,
        end=_default_end(),
        fetch=fetch_yahoo,
        yahoo_symbol=_yahoo_symbol,
        force_recent_refresh=True,
    )
    prices = read_prices(directory, from_database=False)
    return {
        "last_price_date": str(prices["date"].max().date()),
        "tickers": int(prices["ticker"].nunique()),
        "updated_tickers": len(report.get("recent", {})),
    }


def _refresh_macro_panel(run_date: str) -> dict:
    from agent.macro.catalog import SERIES
    from agent.macro.ingest.sources import (
        fetch_fred_vintage_window,
        load_fred_api_key,
    )
    from agent.macro.store.snapshot import (
        read_manifest,
        read_observations,
        snapshot_dir,
        write_snapshot,
    )

    directory = snapshot_dir()
    old = read_observations(directory)
    manifest = read_manifest(directory)
    run_day = pd.Timestamp(run_date)
    prior_day = pd.Timestamp(manifest.get("extraction_date", run_date))
    key = load_fred_api_key()
    if not key:
        raise RuntimeError("FRED_API_KEY is not configured; keeping the saved Macro panel.")

    # Increment only the new vintage dates. The API request still asks for the
    # full stored observation history, so recent revisions to old values are
    # preserved without re-downloading the entire vintage history.
    stored_series = set(old["series"].astype(str))
    if not stored_series:
        raise RuntimeError("The saved Macro panel has no series to refresh.")
    new_frames = []
    # Include the previous retrieval date as a one-day overlap in case the
    # stored extraction date was later than the last vintage actually returned.
    vintage_start = prior_day.strftime("%Y-%m-%d")
    for series in sorted(stored_series & set(SERIES)):
        previous = old.loc[old["series"] == series, "date"]
        observation_start = previous.min().strftime("%Y-%m-%d")
        checkpoint_dir = directory / "checkpoints" / series
        known = old.loc[
            old["series"] == series, ["date", "value", "realtime_start"]
        ].copy()
        frame = _fetch_fred_range_resumable(
            series,
            observation_start,
            run_date,
            vintage_start,
            run_date,
            key,
            checkpoint_dir,
            known_observations=known,
        )
        if frame.empty:
            continue
        meta = SERIES[series]
        frame["observation_date"] = frame["date"]
        frame["release_date"] = frame["realtime_start"]
        frame["retrieved_at"] = pd.Timestamp.now(tz="UTC")
        frame["availability_source"] = "FRED/ALFRED vintage interval"
        frame["series"] = series
        frame["source"] = "FRED API"
        frame["name"] = meta["name"]
        frame["frequency"] = meta["frequency"]
        frame["units"] = meta["units"]
        new_frames.append(frame)

    if not new_frames:
        current = old.copy()
        latest_indexes = current.groupby(["series", "date"])["realtime_start"].idxmax()
        current.loc[latest_indexes, "realtime_end"] = run_day
        checked_manifest = {
            **manifest,
            "extraction_date": run_date,
            "checked_through": run_date,
            "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        }
        point_in_time = dict(checked_manifest.get("point_in_time") or {})
        point_in_time["checked_through"] = run_date
        coverage = dict(point_in_time.get("series_coverage") or {})
        for value in coverage.values():
            value["vintage_end"] = run_date
        point_in_time["series_coverage"] = coverage
        checked_manifest["point_in_time"] = point_in_time
        write_snapshot(directory, current, checked_manifest)
        result = _macro_coverage(current, checked_manifest, refreshed=False)
        result["checked_through"] = run_date
        result["no_new_vintages"] = True
        return result

    combined = pd.concat([old, *new_frames], ignore_index=True)
    combined = combined.drop_duplicates(["series", "date", "realtime_start"], keep="last")
    combined = combined.sort_values(["series", "date", "realtime_start"])
    next_start = combined.groupby(["series", "date"])["realtime_start"].shift(-1)
    combined["realtime_end"] = (next_start - pd.Timedelta(days=1)).fillna(run_day)

    series_coverage = {}
    for series, group in combined.groupby("series"):
        series_coverage[str(series)] = {
            "first": str(group["date"].min().date()),
            "last": str(group["date"].max().date()),
            "vintage_start": str(group["realtime_start"].min().date()),
            "vintage_end": run_date,
            "observations": int(group["date"].nunique()),
            "vintages": int(len(group)),
        }
    updated_manifest = {
        **manifest,
        "schema_version": 2,
        "extraction_date": run_date,
        "checked_through": run_date,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "source": sorted(set(manifest.get("source", [])) | {"FRED API"}),
        "transport": "api",
        "point_in_time": {
            **(manifest.get("point_in_time") or {}),
            "enabled": True,
            "release_date_precision": "date",
            "availability_basis": "FRED/ALFRED vintage intervals",
            "series_coverage": {
                series: {
                    "vintage_start": values["vintage_start"],
                    "vintage_end": values["vintage_end"],
                }
                for series, values in series_coverage.items()
            },
        },
        "series": series_coverage,
    }
    write_snapshot(directory, combined, updated_manifest)
    return _macro_coverage(combined, updated_manifest, refreshed=True)


def _fetch_fred_range_resumable(
    series: str,
    observation_start: str,
    observation_end: str,
    vintage_start: str,
    vintage_end: str,
    key: str,
    checkpoint_dir: Path,
    *,
    known_observations: pd.DataFrame,
) -> pd.DataFrame:
    """Fetch a series/range, verifying an empty vintage window with a snapshot."""
    from agent.macro.ingest.sources import (
        fetch_fred_as_of_snapshot,
        fetch_fred_vintage_window,
    )

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = checkpoint_dir / f"{vintage_start}_{vintage_end}.parquet"
    if checkpoint.is_file():
        return pd.read_parquet(checkpoint)

    try:
        frame = fetch_fred_vintage_window(
            series,
            observation_start=observation_start,
            observation_end=observation_end,
            vintage_start=vintage_start,
            vintage_end=vintage_end,
            key=key,
            timeout=30,
            vintage_batch_size=FRED_VINTAGE_BATCH_SIZE,
        )
    except RuntimeError as error:
        message = str(error)
        if "returned no dates" in message:
            frame = pd.DataFrame(columns=["date", "value", "realtime_start", "realtime_end"])
        elif "HTTP 500" in message:
            try:
                current_values = fetch_fred_as_of_snapshot(
                    series,
                    observation_start=observation_start,
                    observation_end=observation_end,
                    as_of=vintage_end,
                    key=key,
                    timeout=30,
                )
            except RuntimeError:
                current_values = None
            if current_values is not None and _same_fred_values(
                current_values, known_observations
            ):
                # FRED returned the same values at the requested cutoff; this
                # is a valid no-update result, not a failed refresh.
                frame = pd.DataFrame(
                    columns=["date", "value", "realtime_start", "realtime_end"]
                )
            elif (pd.Timestamp(vintage_end) - pd.Timestamp(vintage_start)).days > 2:
                frame = _bisect_fred_range(
                    series, observation_start, observation_end, vintage_start,
                    vintage_end, key, checkpoint_dir, known_observations,
                )
            else:
                raise
        elif "failed after" in message and (
            pd.Timestamp(vintage_end) - pd.Timestamp(vintage_start)
        ).days > 2:
            frame = _bisect_fred_range(
                series, observation_start, observation_end, vintage_start,
                vintage_end, key, checkpoint_dir, known_observations,
            )
        else:
            raise

    temporary = checkpoint.with_suffix(".tmp.parquet")
    frame.to_parquet(temporary, index=False)
    temporary.replace(checkpoint)
    return frame


def _bisect_fred_range(
    series: str,
    observation_start: str,
    observation_end: str,
    vintage_start: str,
    vintage_end: str,
    key: str,
    checkpoint_dir: Path,
    known_observations: pd.DataFrame,
) -> pd.DataFrame:
    start = pd.Timestamp(vintage_start)
    end = pd.Timestamp(vintage_end)
    midpoint = start + (end - start) // 2
    left = _fetch_fred_range_resumable(
        series, observation_start, observation_end, vintage_start,
        midpoint.strftime("%Y-%m-%d"), key, checkpoint_dir,
        known_observations=known_observations,
    )
    right_start = (midpoint + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    right = _fetch_fred_range_resumable(
        series, observation_start, observation_end, right_start,
        vintage_end, key, checkpoint_dir,
        known_observations=known_observations,
    )
    frame = pd.concat([left, right], ignore_index=True)
    return frame.drop_duplicates(["date", "realtime_start"], keep="last")


def _same_fred_values(current: pd.DataFrame, known: pd.DataFrame) -> bool:
    """Return true only when a cutoff snapshot matches all saved latest values."""
    if "date" not in current or "value" not in current:
        return False
    if current.empty:
        return known.empty
    latest = known.sort_values(["date", "realtime_start"]).drop_duplicates(
        "date", keep="last"
    ).copy()
    latest["date"] = pd.to_datetime(latest["date"]).dt.normalize()
    current_values = current.copy()
    current_values["date"] = pd.to_datetime(current_values["date"]).dt.normalize()
    known_values = dict(zip(latest["date"], pd.to_numeric(latest["value"])))
    current_map = dict(zip(current_values["date"], pd.to_numeric(current_values["value"])))
    if set(current_map) != set(known_values):
        return False
    return all(
        math.isclose(float(current_map[day]), float(known_values[day]), rel_tol=1e-12, abs_tol=1e-12)
        for day in current_map
    )


def _macro_coverage(frame: pd.DataFrame, manifest: dict, *, refreshed: bool) -> dict:
    return {
        "last_observation_date": str(frame["date"].max().date()),
        "series": sorted(frame["series"].astype(str).unique()),
        "snapshot_date": str(manifest.get("extraction_date", "unknown")),
        "refreshed": refreshed,
    }
