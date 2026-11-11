"""Columns of the two snapshot tables."""

FILING_COLUMNS = (
    "cik",
    "ticker",
    "form",
    "filing_date",
    "period_of_report",
    "fiscal_year",
    "fiscal_period",
    "accession",
    "primary_document_url",
)

FACT_COLUMNS = (
    "cik",
    "accession",
    "form",
    "filed",
    "concept",
    "tag",
    "taxonomy",
    "unit",
    "value",
    "period_start",
    "period_end",
    "frame",
)
