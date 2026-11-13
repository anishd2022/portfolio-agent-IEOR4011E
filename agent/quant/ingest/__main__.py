"""Build the Quant price snapshot in data/quant/.

    python -m agent.quant.ingest                      # every ticker in data/universe.parquet, Yahoo only
    python -m agent.quant.ingest --tier core          # the 30 core Universe A names (+ the equity filers)
    python -m agent.quant.ingest --ticker SPY --ticker TLT --start 2015-01-01
    python -m agent.quant.ingest --bloomberg-csv data/quant/bloomberg/history.csv
    python -m agent.quant.ingest --bloomberg-xlsx data/quant/bloomberg/all_assets.xlsx

With --bloomberg-xlsx, Bloomberg history from the All Assets sheet is spliced to a
Yahoo live tail for every Quant-owned instrument in that sheet, then merged into
the existing snapshot so S&P / Universe A names you already priced stay put.
Macro's four rate series are skipped. Re-run to refresh. Agents read the snapshot only.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

import pandas as pd

from agent.quant.ingest.sources import fetch_yahoo, read_bloomberg_csv, read_bloomberg_xlsx
from agent.quant.ingest.splice import coverage, outliers, splice, with_returns
from agent.quant.instruments import UNIVERSE_A
from agent.quant.store.snapshot import read_prices, snapshot_dir, write_snapshot
from agent.quant.universe_v2 import BY_TICKER as V2_BY_TICKER
from agent.quant.universe_v2 import MACRO_TICKERS, YAHOO_SYMBOL
from agent.universe import load_universe

DEFAULT_START = "2006-01-01"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Write the Quant price snapshot.")
    parser.add_argument("--ticker", action="append", help="repeatable; default is the whole universe file")
    parser.add_argument("--tier", choices=("core", "all"), default="all", help="Universe A tier to include")
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=None, help="exclusive; default drops today's bar until 6 pm New York")
    parser.add_argument("--bloomberg-csv", type=Path, default=None)
    parser.add_argument("--bloomberg-xlsx", type=Path, default=None, help="team tracker All Assets sheet")
    parser.add_argument(
        "--replace-snapshot",
        action="store_true",
        help="with --bloomberg-xlsx, write only the refreshed tickers instead of merging into the existing snapshot",
    )
    parser.add_argument("--snapshot", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.bloomberg_csv is not None and args.bloomberg_xlsx is not None:
        raise SystemExit("pass only one of --bloomberg-csv or --bloomberg-xlsx")

    out = Path(args.snapshot) if args.snapshot is not None else snapshot_dir()
    seam = {}
    skipped_rates: list[str] = []

    if args.bloomberg_xlsx is not None:
        history = read_bloomberg_xlsx(args.bloomberg_xlsx)
        rate_rows = history.loc[history["ticker"].isin(MACRO_TICKERS)]
        skipped_rates = sorted(rate_rows["ticker"].unique())
        history = history.loc[~history["ticker"].isin(MACRO_TICKERS)]
        tickers = args.ticker or sorted(history["ticker"].unique())
        history = history.loc[history["ticker"].isin(tickers)]
        yahoo_tickers = [name for name in tickers if _yahoo_symbol(name) is not None]
        recent = (
            fetch_yahoo(yahoo_tickers, args.start, args.end or _default_end())
            if yahoo_tickers
            else pd.DataFrame(columns=["ticker", "date", "close", "source"])
        )
        prices, seam = _combine(history, recent)
        if not args.replace_snapshot and (out / "prices.parquet").exists():
            prices = _merge_into_existing(out, prices)
    else:
        tickers = args.ticker or _universe_tickers(args.tier)
        recent = fetch_yahoo(tickers, args.start, args.end or _default_end())
        if args.bloomberg_csv is not None:
            history = read_bloomberg_csv(args.bloomberg_csv)
            history = history.loc[history["ticker"].isin(tickers)]
            prices, seam = _combine(history, recent)
        else:
            prices = with_returns(recent)

    if prices.empty:
        raise SystemExit("no prices written; check tickers and Bloomberg/Yahoo sources")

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
        "skipped_macro_rates": skipped_rates,
    }
    write_snapshot(out, prices, manifest)
    print(
        f"wrote {len(prices):,} rows for {prices['ticker'].nunique()} tickers, "
        f"{manifest['tickers'] and min(v['first'] for v in manifest['tickers'].values())} to {manifest['last_price_date']}",
        flush=True,
    )
    if skipped_rates:
        print(f"skipped Macro rate series: {', '.join(skipped_rates)}", flush=True)
    if flagged:
        print(f"seam check flagged: {', '.join(flagged)}", flush=True)
    if manifest["outliers"]:
        print(f"{len(manifest['outliers'])} outlier days recorded in the manifest", flush=True)


def _yahoo_symbol(ticker: str) -> str | None:
    if ticker in YAHOO_SYMBOL:
        return YAHOO_SYMBOL[ticker]
    if ticker in V2_BY_TICKER and V2_BY_TICKER[ticker].yahoo is None:
        return None
    return ticker


def _combine(history: pd.DataFrame, recent: pd.DataFrame):
    if history.empty and recent.empty:
        return history, {}
    if history.empty:
        return with_returns(recent), {}
    if recent.empty:
        return with_returns(history), {
            ticker: {"spliced": False, "reason": "bloomberg only", "source": "bloomberg"}
            for ticker in sorted(history["ticker"].unique())
        }
    return splice(history, recent)


def _merge_into_existing(directory: Path, refreshed: pd.DataFrame) -> pd.DataFrame:
    existing = read_prices(directory)
    keep = existing.loc[~existing["ticker"].isin(set(refreshed["ticker"]))]
    return with_returns(pd.concat([keep.drop(columns=["ret"], errors="ignore"), refreshed.drop(columns=["ret"], errors="ignore")], ignore_index=True))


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
