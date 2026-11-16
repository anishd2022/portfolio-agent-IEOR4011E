"""Build the Quant price snapshot in data/quant/.

    python -m agent.quant.ingest                      # every ticker in data/universe.parquet, Yahoo only
    python -m agent.quant.ingest --tier core          # the 30 core Universe A names (+ the equity filers)
    python -m agent.quant.ingest --ticker SPY --ticker TLT --start 2015-01-01
    python -m agent.quant.ingest --bloomberg-csv data/quant/bloomberg/history.csv
    python -m agent.quant.ingest --bloomberg-xlsx data/quant/bloomberg/all_assets.xlsx
    python -m agent.quant.ingest --update                     # fill recent gaps + earlier history
    python -m agent.quant.ingest --update --start 1995-01-01  # look further back where Yahoo has it

Every run merges into the existing snapshot: the tickers it pulls are replaced and the
rest stay put. --replace-snapshot writes only the pulled tickers.

With --bloomberg-xlsx (the tracker's All Assets sheet) or --bloomberg-csv, Bloomberg
supplies history and Yahoo the days after it, for indices, FX and futures. Stocks and
ETFs are never taken from Bloomberg: PX_LAST leaves out dividends, so they always come
from Yahoo's adjusted closes. Macro's rate series and anything with no Yahoo feed are
skipped and listed in the manifest. Agents read the snapshot only.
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
from agent.quant.universe_v2 import ADJUSTED_GROUPS, MACRO_TICKERS, YAHOO_SYMBOL
from agent.quant.instruments import BY_TICKER as A_BY_TICKER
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
        help="write only the pulled tickers instead of merging into the existing snapshot",
    )
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument(
        "--update",
        action="store_true",
        help="fill each stored ticker's recent gap and its history back to --start (agent/quant/ingest/update.py)",
    )
    args = parser.parse_args(argv)

    if args.update:
        from agent.quant.ingest.update import update_snapshot

        out = Path(args.snapshot) if args.snapshot is not None else snapshot_dir()
        report = update_snapshot(
            out, tickers=args.ticker, start=args.start, end=args.end or _default_end(),
            fetch=fetch_yahoo, yahoo_symbol=_yahoo_symbol,
        )
        print(
            f"updated {len(report['recent'])} tickers to the latest close, "
            f"{len(report['history'])} back in time, added {len(report['added'])}; "
            f"{len(report['earliest_on_yahoo_after_start'])} start later on Yahoo than {args.start}; "
            f"folded in {report['absorbed_live_files']} live files",
            flush=True,
        )
        for key in ("no_yahoo_feed", "unjoined"):
            if report[key]:
                print(f"{key.replace('_', ' ')}: {', '.join(report[key])}", flush=True)
        return

    if args.bloomberg_csv is not None and args.bloomberg_xlsx is not None:
        raise SystemExit("pass only one of --bloomberg-csv or --bloomberg-xlsx")

    out = Path(args.snapshot) if args.snapshot is not None else snapshot_dir()
    seam = {}
    skipped: dict[str, list[str]] = {}

    history = None
    if args.bloomberg_xlsx is not None:
        history = read_bloomberg_xlsx(args.bloomberg_xlsx)
    elif args.bloomberg_csv is not None:
        history = read_bloomberg_csv(args.bloomberg_csv)

    if history is not None:
        history, skipped = _screen_bloomberg(history)
        tickers = args.ticker or sorted(set(history["ticker"]) | set(skipped.get("price_only_bloomberg", [])))
        history = history.loc[history["ticker"].isin(tickers)]
    else:
        tickers = args.ticker or _universe_tickers(args.tier)

    no_feed = [name for name in tickers if _yahoo_symbol(name) is None]
    if no_feed:
        skipped["no_yahoo_feed"] = sorted(set(skipped.get("no_yahoo_feed", [])) | set(no_feed))
    yahoo_tickers = [name for name in tickers if _yahoo_symbol(name) is not None]
    recent = (
        fetch_yahoo(yahoo_tickers, args.start, args.end or _default_end())
        if yahoo_tickers
        else pd.DataFrame(columns=["ticker", "date", "close", "source"])
    )
    if history is not None:
        history = history.loc[history["ticker"].isin(yahoo_tickers)]
        prices, seam = _combine(history, recent)
    else:
        prices = with_returns(recent)
    if not args.replace_snapshot and (out / "prices.parquet").exists():
        prices = _merge_into_existing(out, prices)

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
        "skipped": skipped,
    }
    write_snapshot(out, prices, manifest)
    print(
        f"wrote {len(prices):,} rows for {prices['ticker'].nunique()} tickers, "
        f"{manifest['tickers'] and min(v['first'] for v in manifest['tickers'].values())} to {manifest['last_price_date']}",
        flush=True,
    )
    for reason, names in skipped.items():
        print(f"skipped ({reason.replace('_', ' ')}): {', '.join(names)}", flush=True)
    if flagged:
        print(f"seam check flagged: {', '.join(flagged)}", flush=True)
    if manifest["outliers"]:
        print(f"{len(manifest['outliers'])} outlier days recorded in the manifest", flush=True)


def _yahoo_symbol(ticker: str) -> str | None:
    """The Yahoo symbol for a known instrument, or None if it has no live Yahoo feed.

    Known means Universe v2, Universe A, or a filer in the universe file (its own ticker).
    """
    if ticker in YAHOO_SYMBOL:
        return YAHOO_SYMBOL[ticker]
    if ticker in V2_BY_TICKER:
        return None
    if ticker in A_BY_TICKER or ticker in _filers():
        return ticker
    return None


def _filers() -> set[str]:
    universe = load_universe()
    return set(universe.loc[universe["filing_tag"].isin(["10-K", "20-F", "40-F"]), "ticker"])


def _screen_bloomberg(history: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Keep the Bloomberg series that may supply history; list the rest by reason.

    Stocks and ETFs (Universe v2 stocks/etfs groups, Universe A, filers) come from Yahoo's
    adjusted closes only, because PX_LAST leaves out dividends. Macro's rates are Macro's.
    A series with no Yahoo feed would go stale after the export, so it is not kept.
    """
    names = set(history["ticker"])
    filers = _filers()
    macro = sorted(names & set(MACRO_TICKERS))
    adjusted = sorted(
        name for name in names - set(macro)
        if (name in V2_BY_TICKER and V2_BY_TICKER[name].group in ADJUSTED_GROUPS)
        or name in A_BY_TICKER or name in filers
    )
    no_feed = sorted(name for name in names - set(macro) - set(adjusted) if _yahoo_symbol(name) is None)
    keep = names - set(macro) - set(adjusted) - set(no_feed)
    skipped = {key: value for key, value in (
        ("macro_rates", macro), ("price_only_bloomberg", adjusted), ("no_yahoo_feed", no_feed)) if value}
    return history.loc[history["ticker"].isin(keep)].copy(), skipped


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
