"""Bring the Quant snapshot up to date, and back to the earliest history Yahoo has.

    python -m agent.quant.ingest --update                     # every stored ticker
    python -m agent.quant.ingest --update --start 1995-01-01  # also look further back
    python -m agent.quant.ingest --update --ticker NVDA       # add a ticker that is not stored yet

For every ticker:
1. recent gap: the days after its last stored close, up to the last complete session;
2. history: if its first stored day is after --start and Yahoo has not already been
   asked back to --start, the earlier days. Yahoo's answer (often the fund's launch
   date) is recorded in the manifest's `history_checked`, so it is not asked again.

Rows are joined on returns (splice.extend), so Yahoo's dividend rescaling leaves no
jump. Live-fetched rows saved by the tools (data/quant/live/) are folded in first and
their files removed, so they become part of the committed, reproducible snapshot.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from agent.quant.ingest.splice import coverage, extend, outliers
from agent.quant.store.snapshot import read_manifest, read_prices, write_snapshot

RECENT_OVERLAP_DAYS = 7  # re-read a week so the join has common days
HISTORY_OVERLAP_DAYS = 14
SLACK_DAYS = 7  # a first day within a week of --start counts as covering it


def update_snapshot(
    directory: Path | str,
    *,
    tickers: list[str] | None = None,
    start: str,
    end: str,
    fetch,
    yahoo_symbol,
    force_recent_refresh: bool = False,
) -> dict:
    """Update the snapshot in place. Returns a report, which is also stored in the manifest."""
    from agent.quant.tools.live import absorb_live

    path = Path(directory)
    stored = read_prices(path)
    try:
        manifest = read_manifest(path)
    except FileNotFoundError:
        manifest = {}
    checked: dict[str, str] = dict(manifest.get("history_checked") or {})

    stored, absorbed = absorb_live(stored, path)
    begin = pd.Timestamp(start)
    stop = pd.Timestamp(end) - pd.Timedelta(days=1)  # end is exclusive
    names = list(dict.fromkeys(tickers or sorted(stored["ticker"].unique())))
    no_feed = sorted(name for name in names if yahoo_symbol(name) is None)
    names = [name for name in names if name not in no_feed]

    first = stored.groupby("ticker")["date"].min()
    last = stored.groupby("ticker")["date"].max()
    known = [name for name in names if name in last.index]
    new = [name for name in names if name not in last.index]

    parts = []
    behind = [name for name in known if last[name] < stop]
    if force_recent_refresh:
        behind = sorted(set(behind) | set(known))
    if behind:
        since = last[behind].min() - pd.Timedelta(days=RECENT_OVERLAP_DAYS)
        parts.append(fetch(behind, since.date().isoformat(), end))
    back = [
        name for name in known
        if first[name] > begin + pd.Timedelta(days=SLACK_DAYS)
        and not (name in checked and pd.Timestamp(checked[name]) <= begin)
    ]
    if back:
        until = first[back].max() + pd.Timedelta(days=HISTORY_OVERLAP_DAYS)
        parts.append(fetch(back, start, until.date().isoformat()))
    if new:
        parts.append(fetch(new, start, end))

    # Join each download on its own. Two downloads for one ticker (old history and the last
    # week) are years apart; joined first, the first recent day would get a "return" measured
    # from years earlier, and that fake return would replace the stored one (16 Nov: USO -52%,
    # HYG +109% on 4 Nov).
    merged, unjoined = stored, []
    for part in parts:
        if part is None or part.empty:
            continue
        merged, missed = extend(merged, part.drop_duplicates(["ticker", "date"], keep="last"))
        unjoined += [name for name in missed if name not in unjoined]

    after_first = merged.groupby("ticker")["date"].min()
    after_last = merged.groupby("ticker")["date"].max()
    for name in back + new:
        checked[name] = min(start, checked.get(name, start))
    report = {
        "ran": date.today().isoformat(),
        "start": start,
        "end_exclusive": end,
        "absorbed_live_files": absorbed,
        "recent": {
            name: {"from": str(last[name].date()), "to": str(after_last[name].date())}
            for name in behind if name in after_last.index and after_last[name] > last[name]
        },
        "history": {
            name: {"from": str(first[name].date()), "to": str(after_first[name].date())}
            for name in back if name in after_first.index and after_first[name] < first[name]
        },
        "earliest_on_yahoo_after_start": sorted(
            name for name in back if name in after_first.index and after_first[name] >= first[name]
        ),
        "added": sorted(name for name in new if name in after_last.index),
        "no_yahoo_feed": no_feed,
        "unjoined": unjoined,
    }
    manifest.update({
        "extraction_date": date.today().isoformat(),
        "last_price_date": str(merged["date"].max().date()),
        "sources": sorted(str(value) for value in merged["source"].unique()),
        "tickers": coverage(merged),
        "outliers": outliers(merged),
        "history_checked": dict(sorted(checked.items())),
        "last_update": report,
    })
    write_snapshot(path, merged, manifest)
    return report
