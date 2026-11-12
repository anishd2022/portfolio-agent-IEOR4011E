"""Universe A: the cross-asset instruments Quant prices.

These are ETFs (plus two crypto spot pairs), not futures. Yahoo's futures tickers are
unadjusted front-month splices: roll jumps and the April 2020 negative oil print break
return-based risk math, and Bloomberg's generic series roll on different rules, so a
Bloomberg history extended with Yahoo would have a seam. ETF returns are what an
investor can hold, and they splice cleanly.

bbg is the Bloomberg ticker used to check the Yahoo series. future is the nearest
Bloomberg generic future, kept for reference and for a futures cross-check later.
Both are to be confirmed on the terminal. "-" means there is no close futures match.

tier "core" is the 30-name set to build and test first. "extended" adds depth.

Run `python -m agent.quant.instruments` to write these rows into data/universe.parquet
next to Fundamental's filer rows.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Instrument:
    ticker: str
    name: str
    asset_class: str  # equity, bond, commodity, fx, crypto (agent/universe.py)
    sleeve: str
    tier: str
    bbg: str
    future: str


def _etf(ticker, name, asset_class, sleeve, tier, future="-"):
    return Instrument(ticker, name, asset_class, sleeve, tier, f"{ticker} US Equity", future)


UNIVERSE_A: tuple[Instrument, ...] = (
    # Equity: broad and regional
    _etf("SPY", "SPDR S&P 500 ETF", "equity", "US large cap", "core", "ES1 Index"),
    _etf("QQQ", "Invesco QQQ (Nasdaq-100)", "equity", "US growth / tech", "core", "NQ1 Index"),
    _etf("IWM", "iShares Russell 2000", "equity", "US small cap", "core", "RTY1 Index"),
    _etf("EFA", "iShares MSCI EAFE", "equity", "Developed ex-US", "core", "MFS1 Index"),
    _etf("EEM", "iShares MSCI Emerging Markets", "equity", "Emerging markets", "core", "MES1 Index"),
    _etf("EWJ", "iShares MSCI Japan", "equity", "Japan", "core", "NK1 Index"),
    _etf("FEZ", "SPDR Euro Stoxx 50", "equity", "Eurozone", "core", "VG1 Index"),
    _etf("FXI", "iShares China Large-Cap", "equity", "China", "core", "XU1 Index (A50, approx.)"),
    _etf("VNQ", "Vanguard Real Estate", "equity", "US REITs", "core"),
    # Equity: sectors
    _etf("XLK", "Technology Select Sector SPDR", "equity", "Sector: technology", "core"),
    _etf("XLF", "Financial Select Sector SPDR", "equity", "Sector: financials", "core"),
    _etf("XLE", "Energy Select Sector SPDR", "equity", "Sector: energy", "core"),
    _etf("XLV", "Health Care Select Sector SPDR", "equity", "Sector: health care", "extended"),
    _etf("XLI", "Industrial Select Sector SPDR", "equity", "Sector: industrials", "extended"),
    _etf("XLU", "Utilities Select Sector SPDR", "equity", "Sector: utilities", "extended"),
    _etf("XLP", "Consumer Staples Select Sector SPDR", "equity", "Sector: staples", "extended"),
    _etf("XLY", "Consumer Discretionary Select Sector SPDR", "equity", "Sector: discretionary", "extended"),
    _etf("XLB", "Materials Select Sector SPDR", "equity", "Sector: materials", "extended"),
    # Rates and credit
    _etf("BIL", "SPDR 1-3 Month T-Bill", "bond", "Cash / T-bills", "core"),
    _etf("SHY", "iShares 1-3 Year Treasury", "bond", "UST short", "extended", "TU1 Comdty"),
    _etf("IEF", "iShares 7-10 Year Treasury", "bond", "UST intermediate", "core", "TY1 Comdty"),
    _etf("TLT", "iShares 20+ Year Treasury", "bond", "UST long", "core", "US1 Comdty"),
    _etf("TIP", "iShares TIPS Bond", "bond", "Inflation-linked", "extended"),
    _etf("AGG", "iShares Core US Aggregate Bond", "bond", "US aggregate", "core"),
    _etf("LQD", "iShares iBoxx IG Corporate", "bond", "IG credit", "core"),
    _etf("HYG", "iShares iBoxx High Yield Corporate", "bond", "HY credit", "core"),
    _etf("EMB", "iShares JPM USD EM Bond", "bond", "EM sovereign (USD)", "extended"),
    # Commodities
    _etf("DBC", "Invesco DB Commodity Index", "commodity", "Broad commodities", "core"),
    _etf("USO", "United States Oil Fund", "commodity", "Energy: WTI crude", "core", "CL1 Comdty"),
    _etf("BNO", "United States Brent Oil Fund", "commodity", "Energy: Brent crude", "extended", "CO1 Comdty"),
    _etf("UNG", "United States Natural Gas Fund", "commodity", "Energy: natural gas", "core", "NG1 Comdty"),
    _etf("GLD", "SPDR Gold Shares", "commodity", "Precious: gold", "core", "GC1 Comdty"),
    _etf("SLV", "iShares Silver Trust", "commodity", "Precious: silver", "core", "SI1 Comdty"),
    _etf("PPLT", "abrdn Platinum Shares", "commodity", "Precious: platinum", "extended", "PL1 Comdty"),
    _etf("CPER", "United States Copper Index Fund", "commodity", "Industrial: copper", "core", "HG1 Comdty"),
    _etf("DBB", "Invesco DB Base Metals (Al, Zn, Cu)", "commodity", "Industrial: base metals", "core", "LA1 / LX1 Comdty (LME)"),
    _etf("DBA", "Invesco DB Agriculture", "commodity", "Agriculture: broad", "core"),
    _etf("CORN", "Teucrium Corn", "commodity", "Agriculture: corn", "extended", "C 1 Comdty"),
    _etf("WEAT", "Teucrium Wheat", "commodity", "Agriculture: wheat", "extended", "W 1 Comdty"),
    _etf("SOYB", "Teucrium Soybean", "commodity", "Agriculture: soybeans", "extended", "S 1 Comdty"),
    # FX
    _etf("UUP", "Invesco DB US Dollar Bullish", "fx", "US dollar index", "core", "DX1 Curncy"),
    _etf("FXE", "Invesco CurrencyShares Euro", "fx", "EUR", "core", "EC1 Curncy"),
    _etf("FXY", "Invesco CurrencyShares Yen", "fx", "JPY", "core", "JY1 Curncy"),
    _etf("FXA", "Invesco CurrencyShares Australian Dollar", "fx", "AUD (commodity FX)", "extended", "AD1 Curncy"),
    # Crypto (spot pairs, trade 7 days a week)
    Instrument("BTC-USD", "Bitcoin / US dollar", "crypto", "Bitcoin", "core", "XBTUSD Curncy", "BTC1 Curncy"),
    Instrument("ETH-USD", "Ether / US dollar", "crypto", "Ether", "extended", "XETUSD Curncy", "-"),
)

BY_TICKER = {instrument.ticker: instrument for instrument in UNIVERSE_A}


def instruments_frame() -> pd.DataFrame:
    return pd.DataFrame([vars(instrument) for instrument in UNIVERSE_A])


def universe_rows(snapshot_date: str) -> pd.DataFrame:
    """Rows in the shared universe schema. ETFs are tagged fund, crypto no-filing."""
    rows = [
        {
            "ticker": instrument.ticker,
            "name": instrument.name,
            "asset_class": instrument.asset_class,
            "cik": pd.NA,
            "filing_tag": "no-filing" if instrument.asset_class == "crypto" else "fund",
            "snapshot_date": snapshot_date,
        }
        for instrument in UNIVERSE_A
    ]
    return pd.DataFrame(rows).astype("string")


def main() -> None:
    from agent.universe import load_universe, universe_path

    path = universe_path()
    current = load_universe(path)
    snapshot = current["snapshot_date"].iloc[0]
    keep = current.loc[~current["ticker"].isin(BY_TICKER)]
    merged = pd.concat([keep, universe_rows(snapshot)], ignore_index=True).astype("string")
    merged.to_parquet(path, index=False)
    load_universe(path)  # re-read so the shared checks run on what was written
    print(f"universe: {len(keep)} existing rows + {len(UNIVERSE_A)} Universe A rows -> {path}")


if __name__ == "__main__":
    main()
