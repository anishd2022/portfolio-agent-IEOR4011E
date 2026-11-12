"""Build the Quant price snapshot in data/quant/.

    python -m agent.quant.ingest                      # every ticker in data/universe.parquet, Yahoo only
    python -m agent.quant.ingest --tier core          # the 30 core Universe A names (+ the equity filers)
    python -m agent.quant.ingest --ticker SPY --ticker TLT --start 2015-01-01
    python -m agent.quant.ingest --bloomberg-csv data/quant/bloomberg/history.csv

With --bloomberg-csv, Bloomberg supplies history up to its last date and Yahoo supplies
the days after it. The manifest records the seam check for every spliced ticker.
Re-run this at the end of a trading day to refresh. The agents read the snapshot only.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

import pandas as pd

from agent.quant.ingest.sources import fetch_yahoo, read_bloomberg_csv
from agent.quant.ingest.splice import coverage, outliers, splice, with_returns
from agent.quant.instruments import UNIVERSE_A
from agent.quant.store.snapshot import snapshot_dir, write_snapshot
from agent.universe import load_universe

DEFAULT_START = "2006-01-01"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write the Quant price snapshot.")
    parser.add_argument("--ticker", action="append", help="repeatable; default is the whole universe file")
    parser.add_argument("--tier", choices=("core", "all"), default="all", help="Universe A tier to include")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=None, help="exclusive; default drops today's bar until 6 pm New York")
    parser.add_argument("--bloomberg-csv", type=Path, default=None)
    parser.add_argument("--snapshot", type=Path, default=None)
    args = parser.parse_args(argv)

    tickers = args.ticker or _universe_tickers(args.tier)
    recent = fetch_yahoo(tickers, args.start, args.end or _default_end())
    seam = {}
    if args.bloomberg_csv is not None:
        history = read_bloomberg_csv(args.bloomberg_csv)
        history = history.loc[history["ticker"].isin(tickers)]
        prices, seam = splice(history, recent)
    else:
        prices = with_returns(recent)

    flagged = [name for name, check in seam.items() if check.get("flag")]
    manifest = {
        "extraction_date": date.today().isoformat(),
        "last_price_date": str(prices["date"].max().date()),
        "start": args.start,
        "price_field": "adjusted close (splits and dividends), simple daily returns",
        "sources": sorted(str(value) for value in prices["source"].unique()),
        "yfinance_version": _version("yfinance"),
        "tickers": coverage(prices),
        "seam_check": seam,
        "seam_flagged": flagged,
        "outliers": outliers(prices),
    }
    write_snapshot(args.snapshot or snapshot_dir(), prices, manifest)
    print(
        f"wrote {len(prices):,} rows for {prices['ticker'].nunique()} tickers, "
        f"{manifest['tickers'] and min(v['first'] for v in manifest['tickers'].values())} to {manifest['last_price_date']}",
        flush=True,
    )
    if flagged:
        print(f"seam check flagged: {', '.join(flagged)}", flush=True)
    if manifest["outliers"]:
        print(f"{len(manifest['outliers'])} outlier days recorded in the manifest", flush=True)


def _default_end() -> str:
    """Yahoo's end date is exclusive. Before 6 pm New York time today's bar is an
    intraday quote, not a close, so stop at yesterday. After 6 pm include today."""
    now = datetime.now(ZoneInfo("America/New_York"))
    end = now.date() + timedelta(days=1) if now.hour >= 18 else now.date()
    return end.isoformat()


def _universe_tickers(tier: str) -> list[str]:
    universe = load_universe()
    names = list(universe["ticker"])
    if tier == "core":
        extended = {i.ticker for i in UNIVERSE_A if i.tier != "core"}
        names = [name for name in names if name not in extended]
    return names


def _version(package: str) -> str | None:
    try:
        from importlib.metadata import version

        return version(package)
    except Exception:
        return None


if __name__ == "__main__":
    main()
