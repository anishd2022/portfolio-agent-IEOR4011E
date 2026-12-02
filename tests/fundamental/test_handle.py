"""handle copies rows, passages, citations, and gaps from the tools it was told to call."""

import pytest

from agent.contract import Gap, Request
from agent.fundamental.handle import handle
from agent.fundamental.tools.get_financials import get_financials
from agent.loop import ModelTurn, ScriptedModel, ToolCall

AS_OF = "2026-11-10"
APPLE_RISK = (
    "The Company\u2019s operations and performance depend significantly "
    "on global and regional economic conditions."
)


def test_apple_revenue_cites_the_10k():
    result = handle(
        Request("What was Apple's revenue last fiscal year?", ("AAPL",), AS_OF),
        model=_script(
            ("get_financials", _line("AAPL", "revenue")),
            text="Apple revenue is 478834000000. Another figure is 123456789.",
        ),
    )
    revenue = _one(result.rows, concept="revenue")
    assert revenue["value"] == 478834000000
    assert revenue["tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    citation = _one_citation(result, "revenue")
    assert citation.source == "filing"
    assert citation.ticker == "AAPL"
    assert citation.date == "2026-11-03"
    assert citation.id == "0000320193-26-000026"
    assert citation.form == "10-K"
    assert citation.period_end == "2026-09-26"
    assert result.gaps == ()
    assert result.passages == ()
    assert "478834000000" in result.text
    assert "123456789" in result.text


def test_caterpillar_revenue_uses_its_own_tag_and_accession():
    result = handle(
        Request("What was Caterpillar's revenue last fiscal year?", ("CAT",), AS_OF),
        model=_script(("get_financials", _line("CAT", "revenue"))),
    )
    revenue = _one(result.rows, concept="revenue")
    assert revenue["value"] == 67589000000
    assert revenue["tag"] == "Revenues"
    citation = _one_citation(result, "revenue")
    assert citation.id == "0000018230-26-000008"
    assert citation.ticker == "CAT"


def test_gross_margin_matches_the_statement_lines_and_cites_them():
    result = handle(
        Request("What was Apple's gross margin last fiscal year?", ("AAPL",), AS_OF),
        model=_script(
            ("get_financials", _line("AAPL", "revenue")),
            ("get_financials", _line("AAPL", "cost_of_revenue")),
            ("compute_ratios", {"ticker": "AAPL", "period": "latest-annual", "ratio": "gross_margin"}),
        ),
    )
    income = get_financials("AAPL", "income", "latest-annual", as_of=AS_OF)
    revenue = income.loc[income["concept"] == "revenue"].iloc[0]
    cost = income.loc[income["concept"] == "cost_of_revenue"].iloc[0]
    margin = _one(result.rows, ratio="gross_margin")
    assert margin["found"]
    assert margin["value"] == pytest.approx((revenue["value"] - cost["value"]) / revenue["value"])
    assert _one_citation(result, "revenue").id == "0000320193-26-000026"
    assert _one_citation(result, "cost_of_revenue").id == "0000320193-26-000026"


def test_named_section_returns_the_sentence_and_the_accession():
    result = handle(
        Request("What are Apple's risk factors?", ("AAPL",), AS_OF),
        model=_script(("get_filing_section", {"ticker": "AAPL", "form": "10-K", "item": "risk factors"})),
    )
    assert len(result.passages) == 1
    passage = result.passages[0]
    assert passage["item"] == "risk_factors"
    assert APPLE_RISK in passage["text"]
    citation = _one_citation(result, "risk_factors")
    assert citation.id == "0000320193-26-000026"
    assert citation.source == "filing"


def test_a_filing_topic_cites_the_company_that_was_asked():
    result = handle(
        Request("What does Apple's 10-K say about China?", ("AAPL",), AS_OF),
        model=_script(("search_filings", {"tickers": "AAPL", "query": "China"})),
    )
    assert result.rows == ()
    assert result.passages
    assert all(passage["ticker"] == "AAPL" for passage in result.passages)
    assert any(
        passage["accession"] == "0000320193-26-000026" and "China" in passage["text"]
        for passage in result.passages
    )
    assert result.citations
    assert {citation.id for citation in result.citations} == {"0000320193-26-000026"}
    assert all(citation.source == "filing" for citation in result.citations)


def test_price_multiple_returns_eps_and_a_price_gap():
    result = handle(
        Request("What is Apple's P/E?", ("AAPL",), AS_OF),
        model=_script(
            ("get_financials", _line("AAPL", "eps_diluted")),
            ("report_gap", {"kind": "price", "name": "AAPL"}),
            text="The multiple is 35.",
        ),
    )
    assert result.gaps == (Gap("price", "AAPL"),)
    assert {row.get("concept") for row in result.rows} == {"eps_diluted"}
    assert all(row.get("ratio") != "p/e" for row in result.rows)
    eps = result.rows[0]
    assert eps["found"]
    assert _one_citation(result, "eps_diluted").id == eps["accession"]
    assert "35" in result.text


def test_sharpe_and_the_treasury_yield_are_gaps_with_no_number():
    sharpe = handle(
        Request("What is Apple's Sharpe ratio over the last year?", ("AAPL",), AS_OF),
        model=_script(("report_gap", {"kind": "portfolio_math", "name": "AAPL"})),
    )
    assert sharpe.gaps == (Gap("portfolio_math", "AAPL"),)
    assert sharpe.rows == ()
    assert sharpe.citations == ()

    yield_result = handle(
        Request("What is the 10-year Treasury yield?", (), AS_OF),
        model=_script(("report_gap", {"kind": "macro_series", "name": "10-year Treasury yield"})),
    )
    assert yield_result.gaps == (Gap("macro_series", "10-year Treasury yield"),)
    assert yield_result.rows == ()
    assert yield_result.citations == ()


def test_revenue_and_oil_keeps_the_filing_and_names_the_price_gap():
    result = handle(
        Request("What was Apple's revenue last fiscal year, and what did oil do?", ("AAPL",), AS_OF),
        model=_script(
            ("get_financials", _line("AAPL", "revenue")),
            ("report_gap", {"kind": "price", "name": "oil"}),
        ),
    )
    assert _one(result.rows, concept="revenue")["value"] == 478834000000
    assert result.gaps == (Gap("price", "oil"),)
    assert all(row.get("concept") != "oil" for row in result.rows)


def test_a_question_does_not_resolve_a_ticker_from_the_words():
    result = handle(
        Request("What was Apple's revenue last fiscal year?", (), AS_OF),
        model=_script(
            ("get_financials", _line("AAPL", "revenue")),
            text="Revenue is 478834000000.",
        ),
    )
    assert result.rows == ()
    assert result.citations == ()
    assert "No ticker was on the request." in result.text
    assert "478834000000" in result.text


def test_unknown_ticker_is_rejected():
    result = handle(
        Request("What was the revenue last fiscal year?", ("NOTREAL",), AS_OF),
        model=_script(("get_financials", _line("NOTREAL", "revenue"))),
    )
    assert result.rows == ()
    assert result.citations == ()


def test_a_missing_line_has_no_citation():
    result = handle(
        Request("What was Caterpillar's total debt last fiscal year?", ("CAT",), AS_OF),
        model=_script(("get_financials", _line("CAT", "total_debt", statement="balance_sheet"))),
    )
    debt = _one(result.rows, concept="total_debt")
    assert not debt["found"]
    assert result.citations == ()


def test_handle_does_not_take_a_price():
    request = Request("What was Apple's revenue last fiscal year?", ("AAPL",), AS_OF)
    with pytest.raises(TypeError):
        handle(request, price=100)  # type: ignore[call-arg]


def test_concept_and_statement_are_enums_and_a_free_text_concept_is_refused():
    model = _script(("get_financials", _line("AAPL", "net income")))
    result = handle(Request("What was Apple's net income?", ("AAPL",), AS_OF), model=model)
    assert result.rows == ()
    tool_replies = [m["content"] for m in model.seen[-1] if m.get("role") == "tool"]
    assert any("Valid concepts: revenue" in reply and "net_income" in reply for reply in tool_replies)

    from agent.fundamental.handle import _tools

    schema = next(t for t in _tools(("AAPL",), AS_OF, None, None) if t.name == "get_financials").parameters
    assert schema["properties"]["statement"]["enum"] == ["income", "balance_sheet", "cash_flow"]
    assert "net_income" in schema["properties"]["concept"]["enum"]
    assert "net income" not in schema["properties"]["concept"]["enum"]


def test_every_tool_but_search_is_strict_and_optional_arguments_are_nullable():
    from agent.fundamental.handle import _tools
    from agent.loop import _schema

    schemas = {t.name: _schema(t)["function"] for t in _tools(("AAPL",), AS_OF, None, None)}
    assert "strict" not in schemas["search_filings"]
    assert "item" not in schemas["search_filings"]["parameters"]["properties"]
    for name in ("get_financials", "compute_ratios", "get_filing_section", "list_filings", "report_gap"):
        function = schemas[name]
        assert function["strict"] is True, name
        params = function["parameters"]
        assert params["additionalProperties"] is False
        assert set(params["required"]) == set(params["properties"])
    concept = schemas["get_financials"]["parameters"]["properties"]["concept"]
    assert concept["type"] == ["string", "null"] and None in concept["enum"]
    assert "gross_margin" in schemas["compute_ratios"]["parameters"]["properties"]["ratio"]["enum"]


def test_a_null_concept_returns_the_whole_statement():
    arguments = {**_line("AAPL", "revenue"), "concept": None}
    result = handle(Request("Apple's income statement?", ("AAPL",), AS_OF), model=_script(("get_financials", arguments)))
    assert {"revenue", "net_income"} <= {row["concept"] for row in result.rows}


def test_user_input_and_not_disclosed_are_gaps():
    model = _script(
        ("report_gap", {"kind": "not_disclosed", "name": "NVDA GPU units shipped"}),
        ("report_gap", {"kind": "user_input", "name": "holdings"}),
        text="NVIDIA does not disclose unit shipments.",
    )
    result = handle(Request("How many GPUs did NVIDIA ship?", ("NVDA",), AS_OF), model=model)
    assert set(result.gaps) == {Gap("not_disclosed", "NVDA GPU units shipped"), Gap("user_input", "holdings")}
    assert result.rows == ()

    from agent.fundamental.handle import _tools

    schema = next(t for t in _tools(("NVDA",), AS_OF, None, None) if t.name == "report_gap").parameters
    assert {"user_input", "not_disclosed"} <= set(schema["properties"]["kind"]["enum"])


def test_the_loop_stops_after_eight_tool_calls():
    turns = [ModelTurn(tool_calls=(ToolCall("get_financials", _line("AAPL", "revenue")),)) for _ in range(9)]
    turns.append(ModelTurn(text="done"))
    model = ScriptedModel(turns)
    result = handle(Request("What was Apple's revenue last fiscal year?", ("AAPL",), AS_OF), model=model)
    assert len(result.rows) == 8
    assert model.turns


def _line(ticker: str, concept: str, statement: str = "income") -> dict:
    return {"ticker": ticker, "statement": statement, "period": "latest-annual", "concept": concept}


def _script(*calls, text: str = "") -> ScriptedModel:
    turns = [ModelTurn(tool_calls=(ToolCall(name, arguments),)) for name, arguments in calls]
    turns.append(ModelTurn(text=text))
    return ScriptedModel(turns)


def _one(rows, concept=None, ratio=None):
    matches = [
        row
        for row in rows
        if (concept is None or row.get("concept") == concept)
        and (ratio is None or row.get("ratio") == ratio)
    ]
    assert len(matches) == 1
    return matches[0]


def _one_citation(result, concept):
    matches = [citation for citation in result.citations if citation.concept == concept]
    assert len(matches) == 1
    return matches[0]


def test_a_filing_citation_is_labelled_with_its_form_and_fiscal_year():
    from agent.fundamental.handle import _citations

    def row(ticker, form, accession):
        return {"ticker": ticker, "form": form, "accession": accession, "found": True,
                "filing_date": "x", "period_end": "y", "concept": "revenue"}

    labels = [c.label for c in _citations([
        row("MSFT", "10-K", "0001193125-26-323660"),
        row("HD", "10-K", "0001628280-26-019436"),
        row("MSFT", "10-Q", "0001193125-26-436133"),
        row("KO", "10-K", "not-in-the-snapshot"),
    ])]
    assert labels == ["MSFT 10-K FY26", "HD 10-K FY25", "MSFT 10-Q Q1 FY27", "KO 10-K"]


def test_a_ratio_only_answer_is_cited_to_its_filing():
    model = _script(("compute_ratios", {"ticker": "AAPL", "period": "latest-annual", "ratio": "gross_margin"}))
    result = handle(Request("What is Apple's gross margin?", ("AAPL",), AS_OF), model=model)
    assert [c.id for c in result.citations] == ["0000320193-26-000026"]
    assert result.citations[0].concept == "gross_margin"
    assert result.citations[0].label == "AAPL 10-K FY26"
