"""Statement lines and the XBRL tags that map to them.

For revenue, a period with more than one tag uses the tag that appears
at the most companies in the snapshot. A tie follows the order here.
For every other concept, the first tag in the tuple wins.
The tag that was used is stored on the fact.
"""

from __future__ import annotations

CONCEPT_TAGS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ),
    "cost_of_revenue": (
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
        "CostOfServices",
    ),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": (
        "NetIncomeLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
        "ProfitLoss",
    ),
    "eps_diluted": ("EarningsPerShareDiluted",),
    "total_assets": ("Assets",),
    "total_liabilities": ("Liabilities",),
    "stockholders_equity": (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ),
    "cash": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ),
    # Only a total the company reported. A company that reports only current and noncurrent parts
    # (CAT, COST, DE, PFE, PG) stays not found; the parts are not added up here.
    # LongTermDebt includes current maturities but not commercial paper or other short-term borrowings.
    "total_debt": (
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        "LongTermDebtAndCapitalLeaseObligations",
        "DebtLongtermAndShorttermCombinedAmount",
        "LongTermDebt",
    ),
    "current_assets": ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "interest_expense": ("InterestExpense",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "shares_diluted": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
}

TAG_TO_CONCEPT = {
    tag: concept
    for concept, tags in CONCEPT_TAGS.items()
    for tag in tags
}

INCOME_CONCEPTS = (
    "revenue",
    "cost_of_revenue",
    "operating_income",
    "net_income",
    "eps_diluted",
    "interest_expense",
    "shares_diluted",
)
BALANCE_SHEET_CONCEPTS = (
    "total_assets",
    "total_liabilities",
    "stockholders_equity",
    "cash",
    "total_debt",
    "current_assets",
    "current_liabilities",
)
CASH_FLOW_CONCEPTS = ("operating_cash_flow",)

STATEMENTS = {
    "income": INCOME_CONCEPTS,
    "balance_sheet": BALANCE_SHEET_CONCEPTS,
    "cash_flow": CASH_FLOW_CONCEPTS,
}

INSTANT_CONCEPTS = frozenset(BALANCE_SHEET_CONCEPTS)

CONCEPT_UNITS = {
    "eps_diluted": "USD/shares",
    "shares_diluted": "shares",
}


def concept_unit(concept: str) -> str:
    return CONCEPT_UNITS.get(concept, "USD")
