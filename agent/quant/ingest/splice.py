"""Long-format price helpers and the Bloomberg-history + Yahoo-update splice.

Splicing is done on returns, not price levels. Yahoo rewrites its whole adjusted
history after each dividend, so a stored Bloomberg level and a fresh Yahoo level
will not line up even when the daily returns do.
"""

from __future__ import annotations

import pandas as pd

OUTLIER = 0.5  # a daily move above 50% is flagged in the manifest, not dropped


def with_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """Add a simple daily return per ticker, on that ticker's own trading days."""
    frame = prices.dropna(subset=["close"]).sort_values(["ticker", "date"]).copy()
    frame["ret"] = frame.groupby("ticker")["close"].pct_change()
    return frame.reset_index(drop=True)


DRIFT = 0.005  # 0.5% a year: about the dividend yield of a bond-heavy or low-yield fund


def splice(history: pd.DataFrame, recent: pd.DataFrame, overlap: int = 20, tolerance: float = 0.002,
           drift: float = DRIFT):
    """Join a history source (Bloomberg) to a recent source (Yahoo) for each ticker.

    Returns come from history up to its last date and from recent after it. Levels are
    rebuilt backwards from the recent source's last close, so the latest price is the
    one the market shows today. The seam report compares the two sources' daily returns
    over the last `overlap` common days and flags a ticker whose largest gap is above
    `tolerance`. It also compares the sources' annualised return over every common day
    and flags a drift above `drift`. Daily gaps miss a source that leaves out dividends,
    because only ex-dividend days differ; the drift does not.
    """
    history = with_returns(history)
    recent = with_returns(recent)
    pieces = []
    report = {}
    for ticker in sorted(set(recent["ticker"]) | set(history["ticker"])):
        old = history.loc[history["ticker"] == ticker].set_index("date")
        new = recent.loc[recent["ticker"] == ticker].set_index("date")
        if old.empty or new.empty:
            only = new if old.empty else old
            pieces.append(only.reset_index())
            report[ticker] = {"spliced": False, "reason": "one source only", "source": str(only["source"].iloc[0])}
            continue

        common = old.index.intersection(new.index)
        tail = common[-overlap:]
        gap = (old.loc[tail, "ret"] - new.loc[tail, "ret"]).abs().dropna()
        both = (old.loc[common, "ret"] - new.loc[common, "ret"]).dropna()
        annual_drift = float(both.mean() * 252) if len(both) else None
        cut = old.index.max()
        rets = pd.concat([old.loc[:, ["ret", "source"]], new.loc[new.index > cut, ["ret", "source"]]])
        rets = rets.sort_index()

        last_close = float(new["close"].iloc[-1])
        growth = (1 + rets["ret"].fillna(0)).cumprod()
        close = last_close * growth / growth.iloc[-1]
        piece = pd.DataFrame({"ticker": ticker, "date": rets.index, "close": close.values, "source": rets["source"].values})
        pieces.append(piece)
        report[ticker] = {
            "spliced": True,
            "cut": str(cut.date()),
            "overlap_days": int(len(gap)),
            "max_abs_gap": float(gap.max()) if len(gap) else None,
            "mean_abs_gap": float(gap.mean()) if len(gap) else None,
            "common_days": int(len(both)),
            "annual_drift": annual_drift,
            "flag": bool(len(gap) == 0 or gap.max() > tolerance or (annual_drift is not None and abs(annual_drift) > drift)),
        }
    joined = with_returns(pd.concat(pieces, ignore_index=True))
    return joined, report


def outliers(prices: pd.DataFrame, threshold: float = OUTLIER) -> list[dict]:
    flagged = prices.loc[(prices["ret"].abs() > threshold) | (prices["close"] <= 0)]
    return [
        {"ticker": str(row.ticker), "date": str(row.date.date()), "close": float(row.close), "ret": float(row.ret)}
        for row in flagged.itertuples()
    ]


def coverage(prices: pd.DataFrame) -> dict:
    summary = {}
    for ticker, group in prices.groupby("ticker"):
        summary[str(ticker)] = {
            "first": str(group["date"].min().date()),
            "last": str(group["date"].max().date()),
            "rows": int(len(group)),
            "sources": sorted(str(value) for value in group["source"].unique()),
        }
    return summary


def extend(stored: pd.DataFrame, fresh: pd.DataFrame, fresh_wins: bool = True) -> tuple[pd.DataFrame, list[str]]:
    """Join new Yahoo rows onto stored rows for the same tickers, on returns.

    Used by `--update` (recent days, newer history) and by live fetching. Yahoo rescales
    its whole adjusted history after each dividend, so a stored level and a fresh level
    differ even when the daily moves agree. Each day's return comes from `fresh` where it
    has one (or from `stored` when fresh_wins is False), else from the other. Levels are
    rebuilt back from the close of whichever source ends last, so the newest price is
    the market's.

    The two sources must share at least one trading day for a ticker, or the return
    across the join would be made up. Such a ticker keeps its stored rows only, and is
    returned in the second value.
    """
    stored = with_returns(stored)
    fresh = with_returns(fresh)
    pieces, unjoined = [], []
    for ticker in sorted(set(stored["ticker"]) | set(fresh["ticker"])):
        old = stored.loc[stored["ticker"] == ticker].set_index("date")
        new = fresh.loc[fresh["ticker"] == ticker].set_index("date")
        if old.empty or new.empty:
            pieces.append((old if new.empty else new).reset_index())
            continue
        if old.index.intersection(new.index).empty:
            unjoined.append(ticker)
            pieces.append(old.reset_index())
            continue
        # Winner's returns where it has them, the other source's elsewhere.
        winner = new if fresh_wins else old
        loser = old if fresh_wins else new
        dates = old.index.union(new.index)
        ret = winner["ret"].reindex(dates).combine_first(loser["ret"].reindex(dates))
        source = winner["source"].reindex(dates).where(winner["ret"].reindex(dates).notna())
        source = source.combine_first(loser["source"].reindex(dates)).combine_first(winner["source"].reindex(dates))
        anchor = new if new.index.max() >= old.index.max() else old
        growth = (1 + ret.fillna(0)).cumprod()
        close = float(anchor["close"].iloc[-1]) * growth / growth.loc[anchor.index.max()]
        pieces.append(pd.DataFrame({"ticker": ticker, "date": dates, "close": close.to_numpy(),
                                    "source": source.to_numpy()}))
    joined = with_returns(pd.concat(pieces, ignore_index=True))
    return joined, unjoined
