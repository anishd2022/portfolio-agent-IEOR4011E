"""Resumable, vintage-window FRED ingestion with atomic chunk checkpoints.

Fetch one series at a time. Each chunk limits release/vintage dates while
querying the full observation history, preserving later revisions to old data.
"""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

import pandas as pd

from agent.macro.catalog import SERIES, normalize_series
from agent.macro.ingest.sources import (
    DEFAULT_VINTAGE_BATCH_SIZE,
    fetch_fred_vintage_window,
    load_fred_api_key,
)
from agent.macro.store.snapshot import read_manifest, read_observations, write_snapshot


def _chunk_ranges(start: str, end: str, months: int) -> list[tuple[str, str]]:
    if months < 1:
        raise ValueError("chunk months must be positive")
    stop = pd.Timestamp(end)
    cursor = pd.Timestamp(start)
    ranges = []
    while cursor <= stop:
        next_cursor = min(cursor + pd.DateOffset(months=months), stop + pd.Timedelta(days=1))
        upper = next_cursor - pd.Timedelta(days=1)
        ranges.append((cursor.strftime("%Y-%m-%d"), upper.strftime("%Y-%m-%d")))
        cursor = next_cursor
    return list(reversed(ranges))


def _fetch_chunks(args) -> None:
    series = normalize_series(args.series)
    api_key = load_fred_api_key()
    if not api_key:
        raise RuntimeError("FRED_API_KEY is required; set it in the ignored .env or environment")
    root = args.checkpoint_dir / series
    root.mkdir(parents=True, exist_ok=True)
    ranges = _chunk_ranges(args.vintage_start, args.vintage_end, args.chunk_months)
    for number, (lower, upper) in enumerate(ranges, start=1):
        key = f"{series}_{lower}_{upper}"
        parquet_path = root / f"{key}.parquet"
        meta_path = root / f"{key}.json"
        if parquet_path.is_file() and meta_path.is_file():
            print(f"[{number}/{len(ranges)}] checkpoint exists: {key}", flush=True)
            continue
        print(f"[{number}/{len(ranges)}] fetching {series} vintages {lower} to {upper}", flush=True)
        frame = _fetch_vintage_window_resumable(
            series,
            args.observation_start,
            args.observation_end,
            lower,
            upper,
            api_key,
            args.timeout,
            args.vintage_batch_size,
            root / "_parts",
        )
        temp_path = parquet_path.with_suffix(".tmp.parquet")
        frame.to_parquet(temp_path, index=False)
        temp_path.replace(parquet_path)
        meta_path.write_text(json.dumps({
            "series": series,
            "observation_start": args.observation_start,
            "observation_end": args.observation_end,
            "vintage_start": lower,
            "vintage_end": upper,
            "rows": len(frame),
            "source": "FRED API / ALFRED vintage intervals",
        }, indent=2) + "\n")
        print(f"    checkpointed {len(frame):,} rows", flush=True)


def _fetch_vintage_window_resumable(
    series: str,
    observation_start: str,
    observation_end: str,
    vintage_start: str,
    vintage_end: str,
    api_key: str,
    timeout: int,
    batch_size: int,
    parts_dir: Path,
) -> pd.DataFrame:
    """Fetch one vintage window, splitting server failures into resumable parts."""
    parts_dir.mkdir(parents=True, exist_ok=True)
    part = parts_dir / f"{vintage_start}_{vintage_end}.parquet"
    if part.is_file():
        return pd.read_parquet(part)
    try:
        frame = fetch_fred_vintage_window(
            series,
            observation_start=observation_start,
            observation_end=observation_end,
            vintage_start=vintage_start,
            vintage_end=vintage_end,
            key=api_key,
            timeout=timeout,
            vintage_batch_size=batch_size,
        )
    except RuntimeError as error:
        message = str(error)
        if "returned no dates" in message:
            frame = pd.DataFrame(columns=["date", "value", "realtime_start", "realtime_end"])
        elif ("HTTP 500" in message or "HTTP 429" in message) and (
            pd.Timestamp(vintage_end) - pd.Timestamp(vintage_start)
        ).days > 2:
            start = pd.Timestamp(vintage_start)
            end = pd.Timestamp(vintage_end)
            midpoint = start + (end - start) // 2
            left = _fetch_vintage_window_resumable(
                series, observation_start, observation_end, vintage_start,
                midpoint.strftime("%Y-%m-%d"), api_key, timeout, batch_size, parts_dir,
            )
            right_start = (midpoint + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            right = _fetch_vintage_window_resumable(
                series, observation_start, observation_end, right_start,
                vintage_end, api_key, timeout, batch_size, parts_dir,
            )
            frame = pd.concat([left, right], ignore_index=True)
            frame = frame.drop_duplicates(["date", "realtime_start"], keep="last")
        else:
            raise
    temporary = part.with_suffix(".tmp.parquet")
    frame.to_parquet(temporary, index=False)
    temporary.replace(part)
    return frame


def _parse_series_coverage(values: list[str]) -> dict[str, tuple[str, str]]:
    coverage = {}
    for value in values:
        parts = value.split(":")
        if len(parts) != 3:
            raise ValueError(f"invalid --series-coverage {value!r}; use SERIES:START:END")
        series = normalize_series(parts[0])
        start, end = parts[1:]
        start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
        if pd.isna(start_ts) or pd.isna(end_ts) or start_ts > end_ts:
            raise ValueError(f"invalid coverage dates for {series}: {start} through {end}")
        if series in coverage:
            raise ValueError(f"duplicate coverage declaration for {series}")
        coverage[series] = (start_ts.strftime("%Y-%m-%d"), end_ts.strftime("%Y-%m-%d"))
    if not coverage:
        raise ValueError("at least one --series-coverage is required")
    return coverage


def _validate_checkpoint_coverage(
    checkpoint_dir: Path, coverage: dict[str, tuple[str, str]], chunk_months: int
) -> None:
    problems = []
    for series, (start, end) in coverage.items():
        expected = set(_chunk_ranges(start, end, chunk_months))
        found = set()
        series_dir = checkpoint_dir / series
        for meta_path in series_dir.glob("*.json"):
            try:
                meta = json.loads(meta_path.read_text())
                if meta.get("series") == series:
                    found.add((meta["vintage_start"], meta["vintage_end"]))
            except (OSError, KeyError, json.JSONDecodeError):
                continue
        missing = sorted(expected - found)
        invalid = sorted(found - expected)
        missing_files = [
            f"{series}_{lower}_{upper}"
            for lower, upper in expected & found
            if not (series_dir / f"{series}_{lower}_{upper}.parquet").is_file()
        ]
        if missing:
            problems.append(f"{series} missing vintage windows: {', '.join(f'{a}..{b}' for a, b in missing)}")
        if invalid:
            problems.append(f"{series} has unexpected vintage windows: {', '.join(f'{a}..{b}' for a, b in invalid)}")
        if missing_files:
            problems.append(f"{series} missing parquet files for: {', '.join(missing_files)}")
    if problems:
        raise RuntimeError("checkpoint coverage is incomplete:\n- " + "\n- ".join(problems))


def _assemble(args) -> None:
    series_coverage = _parse_series_coverage(args.series_coverage)
    _validate_checkpoint_coverage(args.checkpoint_dir, series_coverage, args.chunk_months)
    frames = [read_observations(args.base_snapshot)] if args.base_snapshot else []
    checkpoint_files = sorted(args.checkpoint_dir.glob("*/*.parquet"))
    if not checkpoint_files:
        raise RuntimeError(f"no checkpoint parquet files under {args.checkpoint_dir}")
    for path in checkpoint_files:
        frame = pd.read_parquet(path)
        series = path.parent.name
        meta = SERIES[series]
        if frame.empty:
            continue
        frame["observation_date"] = frame["date"]
        frame["release_date"] = frame["realtime_start"]
        frame["retrieved_at"] = pd.Timestamp.now(tz="UTC")
        frame["availability_source"] = "FRED/ALFRED vintage interval"
        frame["series"] = series
        frame["source"] = "FRED API"
        frame["name"] = meta["name"]
        frame["frequency"] = meta["frequency"]
        frame["units"] = meta["units"]
        frames.append(frame)
    combined = pd.concat(frames, ignore_index=True)
    combined = combined.drop_duplicates(["series", "date", "realtime_start"], keep="last")
    combined = combined.sort_values(["series", "date", "realtime_start"])
    next_start = combined.groupby(["series", "date"])["realtime_start"].shift(-1)
    combined["realtime_end"] = (next_start - pd.Timedelta(days=1)).fillna(pd.Timestamp(args.as_of))
    combined["release_date"] = combined["realtime_start"]
    coverage = {
        name: {
            "first": str(group["date"].min().date()),
            "last": str(group["date"].max().date()),
            "observations": int(group["date"].nunique()),
            "vintages": int(len(group)),
            "first_release": str(group["release_date"].min().date()),
            "last_release": str(group["release_date"].max().date()),
        }
        for name, group in combined.groupby("series")
    }
    base_manifest = read_manifest(args.base_snapshot) if args.base_snapshot else {}
    manifest = {
        **base_manifest,
        "schema_version": 2,
        "extraction_date": args.as_of,
        "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "requested_start": min(value["first"] for value in coverage.values()),
        "requested_end": args.as_of,
        "source": sorted(str(x) for x in combined["source"].unique()),
        "transport": "api",
        "point_in_time": {
            "enabled": True,
            "release_date_precision": "date",
            "availability_basis": "FRED/ALFRED realtime vintage intervals",
            "series_coverage": {
                series: {"vintage_start": start, "vintage_end": end}
                for series, (start, end) in series_coverage.items()
            },
        },
        "series": coverage,
        "pandas_version": pd.__version__,
    }
    write_snapshot(args.output, combined, manifest)
    print(f"assembled {len(combined):,} rows across {len(coverage)} series into {args.output}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="fetch or resume one series in bounded vintage windows")
    fetch.add_argument("--series", required=True, choices=sorted(SERIES))
    fetch.add_argument("--observation-start", default="2006-01-01")
    fetch.add_argument("--observation-end", default=None)
    fetch.add_argument("--vintage-start", default="2006-01-01")
    fetch.add_argument("--vintage-end", default=None)
    fetch.add_argument("--chunk-months", type=int, default=12)
    fetch.add_argument("--vintage-batch-size", type=int, default=DEFAULT_VINTAGE_BATCH_SIZE)
    fetch.add_argument("--timeout", type=int, default=30)
    fetch.add_argument("--checkpoint-dir", type=Path, required=True)
    fetch.set_defaults(func=_fetch_chunks)
    assemble = sub.add_parser("assemble", help="combine checkpoints and an optional existing snapshot")
    assemble.add_argument("--checkpoint-dir", type=Path, required=True)
    assemble.add_argument("--base-snapshot", type=Path, default=None)
    assemble.add_argument("--output", type=Path, required=True)
    assemble.add_argument(
        "--series-coverage", action="append", required=True, metavar="SERIES:START:END",
        help="declared contiguous point-in-time vintage coverage; repeat per series",
    )
    assemble.add_argument("--chunk-months", type=int, default=12)
    assemble.add_argument("--as-of", default=date.today().isoformat())
    assemble.set_defaults(func=_assemble)
    args = parser.parse_args(argv)
    if hasattr(args, "observation_end") and args.observation_end is None:
        args.observation_end = date.today().isoformat()
    if hasattr(args, "vintage_end") and args.vintage_end is None:
        args.vintage_end = date.today().isoformat()
    args.func(args)


if __name__ == "__main__":
    main()
