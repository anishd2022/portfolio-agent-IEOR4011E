"""Build the local Macro snapshot.

    python -m agent.macro.ingest
    python -m agent.macro.ingest --transport api
    python -m agent.macro.ingest --start 2006-01-01 --end 2026-11-10
    python -m agent.macro.ingest --series DGS10 --snapshot /tmp/macro
    python -m agent.macro.ingest --transport api --series SOFR --start 2025-01-01 \\
        --vintage-batch-size 25 --snapshot /tmp/macro-sofr

The end date is inclusive. The agent itself never runs this network job.
For historical API ingests, smaller --vintage-batch-size values bound each
ALFRED output_type=3 response. The default is 25; use small date ranges and a
temporary --snapshot path while validating large or daily series.
"""

from __future__ import annotations

import argparse
from datetime import date
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from agent.macro.catalog import SERIES
from agent.macro.ingest.sources import (
    DEFAULT_VINTAGE_BATCH_SIZE,
    TRANSPORTS,
    fetch_fred,
    load_fred_api_key,
)
from agent.macro.store.snapshot import snapshot_dir, write_snapshot

DEFAULT_START = "2006-01-01"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Write the Macro FRED snapshot. For API vintage history, use smaller "
            "--vintage-batch-size values and ingest to a temporary --snapshot "
            "directory first; large daily-series vintage responses may be slow."
        )
    )
    parser.add_argument("--series", action="append", help="repeatable; default is the approved catalog")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=None, help="inclusive; default is today")
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument(
        "--transport",
        choices=TRANSPORTS,
        default="auto",
        help="auto uses the API when FRED_API_KEY is set, otherwise CSV",
    )
    parser.add_argument("--timeout", type=int, default=30, help="seconds per network attempt")
    parser.add_argument(
        "--vintage-batch-size",
        type=int,
        default=DEFAULT_VINTAGE_BATCH_SIZE,
        help="ALFRED vintage dates per API request; lower values reduce response size",
    )
    args = parser.parse_args(argv)

    names = args.series or list(SERIES)
    end = args.end or date.today().isoformat()
    key_available = bool(load_fred_api_key())
    selected_transport = (
        "api" if args.transport == "api" or (args.transport == "auto" and key_available) else "csv"
    )
    print(f"FRED ingest transport: {selected_transport}", flush=True)
    frame = fetch_fred(
        names,
        args.start,
        end,
        timeout=args.timeout,
        transport=args.transport,
        vintage_batch_size=args.vintage_batch_size,
    )
    coverage = {
        series: {
            "first": str(group["date"].min().date()),
            "last": str(group["date"].max().date()),
            "observations": int(group["date"].nunique()),
            "vintages": int(len(group)),
            "first_release": str(group["release_date"].min().date()),
            "last_release": str(group["release_date"].max().date()),
        }
        for series, group in frame.groupby("series")
    }
    manifest = {
        "schema_version": 2,
        "extraction_date": date.today().isoformat(),
        "retrieved_at": frame["retrieved_at"].max().isoformat(),
        "requested_start": args.start,
        "requested_end": end,
        "source": sorted(str(value) for value in frame["source"].unique()),
        "transport": selected_transport,
        "point_in_time": {
            "enabled": selected_transport == "api",
            "release_date_precision": "date",
            "availability_basis": (
                "FRED/ALFRED realtime vintage intervals"
                if selected_transport == "api"
                else "snapshot retrieval fallback; historical publication dates unavailable"
            ),
        },
        "series": coverage,
        "pandas_version": _version("pandas"),
    }
    write_snapshot(args.snapshot or snapshot_dir(), frame, manifest)
    print(
        f"wrote {len(frame):,} vintage rows for {frame['series'].nunique()} FRED series "
        f"through {max(value['last'] for value in coverage.values())}",
        flush=True,
    )


def _version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


if __name__ == "__main__":
    main()
