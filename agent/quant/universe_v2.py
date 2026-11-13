"""Universe v2: the Bloomberg All Assets map, kept to instruments with a live Yahoo feed.

Every Quant instrument here has a Yahoo symbol, so the snapshot can be refreshed
every day. Series with no Yahoo twin (MXEF and the Bloomberg bond total-return
indices) were removed: after the last terminal export they would go stale, and any
multi-asset number that named them would quietly end at the export date. The bond
ETFs in Universe A (AGG, TLT, IEF, LQD, HYG) cover the same exposures.

Rates belong to Macro (FRED). Their Bloomberg tickers are listed in MACRO_TICKERS only
so the All Assets ingest can recognise and skip them.

Groups and what their prices are:
- stocks, etfs: Yahoo adjusted closes only. Bloomberg PX_LAST leaves out dividends,
  so the All Assets ingest never uses it for these.
- indices: price indices (no dividends), the same on Bloomberg and Yahoo. VIX is a
  volatility index; it is not investable and works as a factor, not a position.
- fx: spot rates (no carry).
- energy, metals, agriculture: front-month futures, not adjusted for rolls. Returns
  jump at each roll, and WTI closed at -37.63 on 20 April 2020. The tools refuse a
  window with a non-positive price and label every futures row. The Universe A ETFs
  (USO, BNO, UNG, GLD, SLV, PPLT, CORN, WEAT, SOYB) are the investable alternative.

Run `python -m agent.quant.universe_v2` to add the instruments that are not already
there to data/universe.parquet.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Asset:
    ticker: str
    name: str
    group: str
    asset_class: str
    bbg: str
    yahoo: str | None  # None => no live Yahoo refresh
    owner: str  # quant | macro


UNIVERSE_V2: tuple[Asset, ...] = (
    # Equity stocks
    Asset("AAPL", "Apple", "stocks", "equity", "AAPL US Equity", "AAPL", "quant"),
    Asset("AMZN", "Amazon", "stocks", "equity", "AMZN US Equity", "AMZN", "quant"),
    Asset("BA", "Boeing", "stocks", "equity", "BA US Equity", "BA", "quant"),
    Asset("CAT", "Caterpillar", "stocks", "equity", "CAT US Equity", "CAT", "quant"),
    Asset("COST", "Costco", "stocks", "equity", "COST US Equity", "COST", "quant"),
    Asset("CSCO", "Cisco", "stocks", "equity", "CSCO US Equity", "CSCO", "quant"),
    Asset("DIS", "Disney", "stocks", "equity", "DIS US Equity", "DIS", "quant"),
    Asset("GOOG", "Alphabet Class C", "stocks", "equity", "GOOG US Equity", "GOOG", "quant"),
    Asset("GOOGL", "Alphabet Class A", "stocks", "equity", "GOOGL US Equity", "GOOGL", "quant"),
    Asset("HD", "Home Depot", "stocks", "equity", "HD US Equity", "HD", "quant"),
    Asset("JNJ", "Johnson & Johnson", "stocks", "equity", "JNJ US Equity", "JNJ", "quant"),
    Asset("JPM", "JPMorgan Chase", "stocks", "equity", "JPM US Equity", "JPM", "quant"),
    Asset("KO", "Coca-Cola", "stocks", "equity", "KO US Equity", "KO", "quant"),
    Asset("MSFT", "Microsoft", "stocks", "equity", "MSFT US Equity", "MSFT", "quant"),
    Asset("NKE", "Nike", "stocks", "equity", "NKE US Equity", "NKE", "quant"),
    Asset("NVDA", "NVIDIA", "stocks", "equity", "NVDA US Equity", "NVDA", "quant"),
    Asset("PEP", "PepsiCo", "stocks", "equity", "PEP US Equity", "PEP", "quant"),
    Asset("PFE", "Pfizer", "stocks", "equity", "PFE US Equity", "PFE", "quant"),
    Asset("PG", "Procter & Gamble", "stocks", "equity", "PG US Equity", "PG", "quant"),
    Asset("UNH", "UnitedHealth", "stocks", "equity", "UNH US Equity", "UNH", "quant"),
    Asset("WMT", "Walmart", "stocks", "equity", "WMT US Equity", "WMT", "quant"),
    # Equity ETFs
    Asset("SPY", "SPDR S&P 500 ETF", "etfs", "equity", "SPY US Equity", "SPY", "quant"),
    Asset("QQQ", "Invesco QQQ", "etfs", "equity", "QQQ US Equity", "QQQ", "quant"),
    Asset("IWM", "iShares Russell 2000", "etfs", "equity", "IWM US Equity", "IWM", "quant"),
    Asset("EFA", "iShares MSCI EAFE", "etfs", "equity", "EFA US Equity", "EFA", "quant"),
    Asset("EWJ", "iShares MSCI Japan", "etfs", "equity", "EWJ US Equity", "EWJ", "quant"),
    Asset("XLK", "Technology Select Sector SPDR", "etfs", "equity", "XLK US Equity", "XLK", "quant"),
    Asset("XLF", "Financial Select Sector SPDR", "etfs", "equity", "XLF US Equity", "XLF", "quant"),
    Asset("XLE", "Energy Select Sector SPDR", "etfs", "equity", "XLE US Equity", "XLE", "quant"),
    Asset("XLV", "Health Care Select Sector SPDR", "etfs", "equity", "XLV US Equity", "XLV", "quant"),
    Asset("XLI", "Industrial Select Sector SPDR", "etfs", "equity", "XLI US Equity", "XLI", "quant"),
    Asset("XLU", "Utilities Select Sector SPDR", "etfs", "equity", "XLU US Equity", "XLU", "quant"),
    Asset("XLP", "Consumer Staples Select Sector SPDR", "etfs", "equity", "XLP US Equity", "XLP", "quant"),
    Asset("XLY", "Consumer Discretionary Select Sector SPDR", "etfs", "equity", "XLY US Equity", "XLY", "quant"),
    Asset("XLB", "Materials Select Sector SPDR", "etfs", "equity", "XLB US Equity", "XLB", "quant"),
    # Indices
    Asset("SX5E", "EURO STOXX 50", "indices", "equity", "SX5E Index", "^STOXX50E", "quant"),
    Asset("HSI", "Hang Seng Index", "indices", "equity", "HSI Index", "^HSI", "quant"),
    Asset("VIX", "CBOE Volatility Index", "indices", "equity", "VIX Index", "^VIX", "quant"),
    # FX
    Asset("DXY", "US Dollar Index", "fx", "fx", "DXY Curncy", "DX-Y.NYB", "quant"),
    Asset("EURUSD", "EUR/USD", "fx", "fx", "EURUSD Curncy", "EURUSD=X", "quant"),
    Asset("GBPUSD", "GBP/USD", "fx", "fx", "GBPUSD Curncy", "GBPUSD=X", "quant"),
    Asset("USDJPY", "USD/JPY", "fx", "fx", "USDJPY Curncy", "JPY=X", "quant"),
    Asset("AUDUSD", "AUD/USD", "fx", "fx", "AUDUSD Curncy", "AUDUSD=X", "quant"),
    Asset("USDCAD", "USD/CAD", "fx", "fx", "USDCAD Curncy", "CAD=X", "quant"),
    Asset("USDCHF", "USD/CHF", "fx", "fx", "USDCHF Curncy", "CHF=X", "quant"),
    # Energy futures
    Asset("WTI", "WTI Crude Oil Front Month", "energy", "commodity", "CL1 Comdty", "CL=F", "quant"),
    Asset("Brent", "Brent Crude Oil Front Month", "energy", "commodity", "CO1 Comdty", "BZ=F", "quant"),
    Asset("NatGas", "Henry Hub Natural Gas Front Month", "energy", "commodity", "NG1 Comdty", "NG=F", "quant"),
    Asset("HeatOil", "Heating Oil Front Month", "energy", "commodity", "HO1 Comdty", "HO=F", "quant"),
    # Metals futures
    Asset("Gold", "Gold Front Month", "metals", "commodity", "GC1 Comdty", "GC=F", "quant"),
    Asset("Silver", "Silver Front Month", "metals", "commodity", "SI1 Comdty", "SI=F", "quant"),
    Asset("Platinum", "Platinum Front Month", "metals", "commodity", "PL1 Comdty", "PL=F", "quant"),
    Asset("Palladium", "Palladium Front Month", "metals", "commodity", "PA1 Comdty", "PA=F", "quant"),
    # Agriculture futures
    Asset("Corn", "Corn Front Month", "agriculture", "commodity", "C 1 Comdty", "ZC=F", "quant"),
    Asset("Soybeans", "Soybeans Front Month", "agriculture", "commodity", "S 1 Comdty", "ZS=F", "quant"),
    Asset("Wheat", "Wheat Front Month", "agriculture", "commodity", "W 1 Comdty", "ZW=F", "quant"),
    Asset("Coffee", "Coffee Front Month", "agriculture", "commodity", "KC1 Comdty", "KC=F", "quant"),
    Asset("Sugar", "Sugar Front Month", "agriculture", "commodity", "SB1 Comdty", "SB=F", "quant"),
    Asset("Cocoa", "Cocoa Front Month", "agriculture", "commodity", "CC1 Comdty", "CC=F", "quant"),
    Asset("Cotton", "Cotton Front Month", "agriculture", "commodity", "CT1 Comdty", "CT=F", "quant"),
)

BY_TICKER = {asset.ticker: asset for asset in UNIVERSE_V2}
BY_BBG = {asset.bbg.lower(): asset for asset in UNIVERSE_V2}
YAHOO_SYMBOL = {asset.ticker: asset.yahoo for asset in UNIVERSE_V2 if asset.yahoo}
QUANT_TICKERS = [asset.ticker for asset in UNIVERSE_V2 if asset.owner == "quant"]

# Bloomberg rate series in the All Assets sheet. Macro owns rates (FRED); the ingest skips these.
MACRO_TICKERS = ["USGG2YR", "USGG10YR", "USGG30YR", "USGGBE10"]

# Groups whose Bloomberg PX_LAST must not replace Yahoo adjusted closes.
ADJUSTED_GROUPS = frozenset({"stocks", "etfs"})
FUTURES_GROUPS = frozenset({"energy", "metals", "agriculture"})
FUTURES = frozenset(asset.ticker for asset in UNIVERSE_V2 if asset.group in FUTURES_GROUPS)
NOT_INVESTABLE = frozenset({"VIX"})

FUTURES_WARNING = "front-month future, not adjusted for rolls: returns jump at each roll"
VIX_WARNING = "VIX is a volatility index and is not investable; use it as a factor, not a position"


def warnings_for(tickers) -> list[str]:
    """Plain-language caveats a tool row must carry for these instruments."""
    names = set(tickers)
    notes = []
    futures = sorted(names & FUTURES)
    if futures:
        notes.append(f"{', '.join(futures)}: {FUTURES_WARNING}")
    if names & NOT_INVESTABLE:
        notes.append(VIX_WARNING)
    return notes


def universe_rows(snapshot_date: str, skip: set[str]) -> "pd.DataFrame":
    import pandas as pd

    rows = []
    for asset in UNIVERSE_V2:
        if asset.owner != "quant" or asset.ticker in skip:
            continue
        suffix = " (front-month future)" if asset.ticker in FUTURES else ""
        rows.append({
            "ticker": asset.ticker,
            "name": asset.name + suffix,
            "asset_class": asset.asset_class,
            "cik": pd.NA,
            "filing_tag": "no-filing",
            "snapshot_date": snapshot_date,
        })
    return pd.DataFrame(rows).astype("string")


def main() -> None:
    import pandas as pd

    from agent.universe import load_universe, universe_path

    path = universe_path()
    current = load_universe(path)
    added = universe_rows(current["snapshot_date"].iloc[0], set(current["ticker"]))
    merged = pd.concat([current, added], ignore_index=True).astype("string")
    merged.to_parquet(path, index=False)
    load_universe(path)
    print(f"universe: {len(current)} rows + {len(added)} Universe v2 rows -> {path}")


if __name__ == "__main__":
    main()
