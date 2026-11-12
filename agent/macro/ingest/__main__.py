"""Build the local Macro snapshot.

    python -m agent.macro.ingest
    python -m agent.macro.ingest --start 2006-01-01 --end 2026-11-10
    python -m agent.macro.ingest --series DGS10 --snapshot /tmp/macro

The end date is inclusive. The agent itself never runs this network job.
"""

from __future__ import annotations

import argparse
from datetime import date
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from agent.macro.catalog import SERIES
from agent.macro.ingest.sources import fetch_fred
from agent.macro.store.snapshot import snapshot_dir, write_snapshot

DEFAULT_START = "2006-01-01"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write the Macro FRED snapshot.")
    parser.add_argument("--series", action="append", help="repeatable; default is the approved catalog")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=None, help="inclusive; default is today")
    parser.add_argument("--snapshot", type=Path, default=None)
    args = parser.parse_args(argv)

    names = args.series or list(SERIES)
    end = args.end or date.today().isoformat()
    frame = fetch_fred(names, args.start, end)
    coverage = {
        series: {
            "first": str(group["date"].min().date()),
            "last": str(group["date"].max().date()),
            "observations": int(len(group)),
        }
        for series, group in frame.groupby("series")
    }
    manifest = {
        "extraction_date": date.today().isoformat(),
        "requested_start": args.start,
        "requested_end": end,
        "source": "FRED fredgraph.csv",
        "series": coverage,
        "pandas_version": _version("pandas"),
    }
    write_snapshot(args.snapshot or snapshot_dir(), frame, manifest)
    print(
        f"wrote {len(frame):,} rows for {frame['series'].nunique()} FRED series "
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
