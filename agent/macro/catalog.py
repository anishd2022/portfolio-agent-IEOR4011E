"""The small, approved FRED universe for the Macro agent."""

from __future__ import annotations

SERIES = {
    "DFF": {
        "name": "Effective Federal Funds Rate",
        "factor": "rates",
        "frequency": "daily",
        "units": "percent",
    },
    "DGS2": {
        "name": "2-Year Treasury Constant Maturity Rate",
        "factor": "yield_curve",
        "frequency": "daily",
        "units": "percent",
    },
    "DGS10": {
        "name": "10-Year Treasury Constant Maturity Rate",
        "factor": "yield_curve",
        "frequency": "daily",
        "units": "percent",
    },
    "DGS5": {
        "name": "5-Year Treasury Constant Maturity Rate",
        "factor": "yield_curve",
        "frequency": "daily",
        "units": "percent",
    },
    "SOFR": {
        "name": "Secured Overnight Financing Rate",
        "factor": "rates",
        "frequency": "daily",
        "units": "percent",
    },
    "DFII10": {
        "name": "10-Year Treasury Inflation-Indexed Security Rate",
        "factor": "real_rates",
        "frequency": "daily",
        "units": "percent",
    },
    "T10YIE": {
        "name": "10-Year Breakeven Inflation Rate",
        "factor": "inflation_expectations",
        "frequency": "daily",
        "units": "percent",
    },
    "CPIAUCSL": {
        "name": "Consumer Price Index for All Urban Consumers: All Items",
        "factor": "inflation",
        "frequency": "monthly",
        "units": "index 1982-1984=100",
    },
    "GDPC1": {
        "name": "Real Gross Domestic Product",
        "factor": "growth",
        "frequency": "quarterly",
        "units": "billions of chained 2017 dollars, SAAR",
    },
    "UNRATE": {
        "name": "Unemployment Rate",
        "factor": "labor",
        "frequency": "monthly",
        "units": "percent",
    },
}

ALIASES = {
    "fed funds": "DFF",
    "federal funds": "DFF",
    "2-year treasury": "DGS2",
    "2y treasury": "DGS2",
    "10-year treasury": "DGS10",
    "10y treasury": "DGS10",
    "5-year treasury": "DGS5",
    "5y treasury": "DGS5",
    "sofr": "SOFR",
    "10-year real yield": "DFII10",
    "10y real yield": "DFII10",
    "10-year breakeven inflation": "T10YIE",
    "10y breakeven": "T10YIE",
    "cpi": "CPIAUCSL",
    "inflation": "CPIAUCSL",
    "real gdp": "GDPC1",
    "gdp": "GDPC1",
    "unemployment": "UNRATE",
}


def normalize_series(series: str) -> str:
    value = str(series).strip()
    upper = value.upper()
    if upper in SERIES:
        return upper
    alias = ALIASES.get(value.lower())
    if alias:
        return alias
    raise ValueError(
        f"unknown macro series: {series}. Use one of {', '.join(SERIES)}"
    )

