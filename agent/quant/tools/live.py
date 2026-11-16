"""Live fetching: Quant downloads missing prices from Yahoo while answering. Off by default.

Turn it on with QUANT_LIVE_FETCH=1 in .env. With it off (the default, and what every
evaluation run uses), Quant answers from the committed snapshot only, as master.md says.

With it on, a tool that needs prices the snapshot does not hold fetches them first:
- days after a ticker's last stored close, up to as_of (the last complete session);
- days before its first stored day, back to the window start, where Yahoo has them;
- a whole window for a ticker in the universe file that is not stored at all, such as
  one of the S&P 500 stocks Quant has not priced yet.

Fetched rows are saved as their own file under data/quant/live/ (gitignored), written
to a temporary name and renamed, so agents running in parallel never write one file.
They join the snapshot on returns in memory; committed rows win where both have a day.
Every tool row that uses a live day carries `live_fetch: true` and a warning, because
its number is not reproducible from the committed snapshot. `python -m agent.quant.ingest
--update` folds the live files into the snapshot and removes them.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import pandas as pd

ENV = "QUANT_LIVE_FETCH"
FOLDER = "live"
LIVE_SOURCE = "yahoo-live"
LIVE_WARNING = (
    "includes prices fetched live from Yahoo while answering, not in the committed snapshot; "
    "run `python -m agent.quant.ingest --update` to make this number reproducible"
)

# Tests replace this with a fake. Signature: fetch(tickers, start, end_exclusive) -> long frame.
FETCH = None
_env_loaded = False
_tried: set[tuple[str, str, str]] = set()


def enabled() -> bool:
    global _env_loaded
    if not _env_loaded:
        from agent.loop import _load_env

        _load_env()
        _env_loaded = True
    return os.environ.get(ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def live_dir(snapshot: Path | str) -> Path:
    return Path(snapshot) / FOLDER


def overlay_key(snapshot: Path | str) -> tuple:
    folder = live_dir(snapshot)
    if not folder.is_dir():
        return ()
    return tuple(sorted((p.name, p.stat().st_mtime) for p in folder.glob("*.parquet")))


def _files(snapshot: Path | str) -> list[Path]:
    folder = live_dir(snapshot)
    if not folder.is_dir():
        return []
    return sorted(folder.glob("*.parquet"), key=lambda file: file.stat().st_mtime)


def _read(file: Path) -> pd.DataFrame:
    frame = pd.read_parquet(file)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["source"] = LIVE_SOURCE
    return frame.drop_duplicates(["ticker", "date"], keep="last")


def read_live(snapshot: Path | str) -> pd.DataFrame:
    files = _files(snapshot)
    if not files:
        return pd.DataFrame(columns=["ticker", "date", "close", "source"])
    return pd.concat([_read(file) for file in files], ignore_index=True).drop_duplicates(["ticker", "date"], keep="last")


def _join_files(base: pd.DataFrame, files: list[Path], source: str | None = None) -> pd.DataFrame:
    """Join live files one at a time, oldest first. Each file is one download, so its days
    are contiguous; two files for one ticker can be years apart (a backfill and a recent
    fill), and joining them before computing returns would invent a return across the gap."""
    from agent.quant.ingest.splice import extend

    for file in files:
        frame = _read(file)
        if source:
            frame = frame.assign(source=source)
        touched = set(frame["ticker"])
        keep = base.loc[~base["ticker"].isin(touched)]
        joined, _ = extend(base.loc[base["ticker"].isin(touched)], frame, fresh_wins=False)
        base = pd.concat([keep, joined], ignore_index=True)
    base["ticker"] = base["ticker"].astype("string")
    base["source"] = base["source"].astype("string")
    return base


def combine(base: pd.DataFrame, snapshot: Path | str) -> pd.DataFrame:
    """The committed rows plus the live files, joined on returns. Committed rows win on a shared day."""
    files = _files(snapshot)
    return _join_files(base, files) if files else base


def absorb_live(stored: pd.DataFrame, snapshot: Path | str) -> tuple[pd.DataFrame, int]:
    """For the update job: fold the live files into the stored rows and delete the files."""
    files = _files(snapshot)
    if not files:
        return stored, 0
    joined = _join_files(stored, files, source="yahoo")
    for file in files:
        file.unlink()
    return joined, len(files)


def ensure(names, begin: pd.Timestamp, stop: pd.Timestamp, frame: pd.DataFrame, snapshot: Path | str) -> bool:
    """Fetch what the window needs and the snapshot lacks. Returns True if anything was saved."""
    from agent.quant.ingest.__main__ import _yahoo_symbol

    fetch = FETCH or _default_fetch
    earliest = _read_earliest(snapshot)
    saved = False
    for name in dict.fromkeys(names):
        if _yahoo_symbol(name) is None:
            continue
        rows = frame.loc[frame["ticker"] == name, "date"]
        needs = []
        if rows.empty:
            needs.append((begin, stop))
        else:
            first, last = rows.min(), rows.max()
            known_first = pd.Timestamp(earliest[name]) if name in earliest else None
            if begin < first - pd.Timedelta(days=7) and (known_first is None or known_first > begin):
                if known_first is None or first > known_first:
                    needs.append((begin, first + pd.Timedelta(days=14)))
            if stop > last + pd.Timedelta(days=3):
                needs.append((last - pd.Timedelta(days=7), stop))
        for a, b in needs:
            key = (name, str(a.date()), str(b.date()))
            if key in _tried:
                continue
            _tried.add(key)
            got = fetch([name], str(a.date()), str((b + pd.Timedelta(days=1)).date()))
            if got is None or got.empty:
                continue
            _write_overlay(snapshot, got.loc[:, ["ticker", "date", "close"]].assign(source=LIVE_SOURCE))
            saved = True
            got_first = pd.Timestamp(got["date"].min())
            if a == begin and not rows.empty and got_first > begin + pd.Timedelta(days=7):
                # Yahoo really starts later than asked (a fund's launch): remember it so a later
                # question does not ask again. Data from the asked date is not a start, so a
                # question further back can still fetch.
                _write_earliest(snapshot, name, begin, got_first)
    return saved


def live_tickers(frame: pd.DataFrame, names, begin, stop) -> list[str]:
    picked = frame.loc[
        frame["ticker"].isin(list(names)) & (frame["source"] == LIVE_SOURCE)
        & (frame["date"] >= pd.Timestamp(begin)) & (frame["date"] <= pd.Timestamp(stop))
    ]
    return sorted(picked["ticker"].unique())


def _default_fetch(tickers, start, end):
    from agent.quant.ingest.sources import fetch_yahoo

    return fetch_yahoo(list(tickers), start, end)


def _write_overlay(snapshot, frame: pd.DataFrame) -> None:
    folder = live_dir(snapshot)
    folder.mkdir(parents=True, exist_ok=True)
    ticker = str(frame["ticker"].iloc[0]).replace("/", "_")
    final = folder / f"{ticker}__{uuid.uuid4().hex[:12]}.parquet"
    temporary = final.with_suffix(".tmp")
    frame.to_parquet(temporary, index=False)
    os.replace(temporary, final)


def _read_earliest(snapshot) -> dict[str, str]:
    file = live_dir(snapshot) / "earliest.json"
    try:
        return json.loads(file.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _write_earliest(snapshot, name: str, asked: pd.Timestamp, got: pd.Timestamp) -> None:
    """Remember that Yahoo starts at `got` for this ticker, so a later question does not ask again."""
    folder = live_dir(snapshot)
    folder.mkdir(parents=True, exist_ok=True)
    data = _read_earliest(snapshot)
    data[name] = str(got.date())
    temporary = folder / f"earliest.{uuid.uuid4().hex[:8]}.tmp"
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True))
    os.replace(temporary, folder / "earliest.json")
