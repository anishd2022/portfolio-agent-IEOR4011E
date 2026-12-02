"""Quant-only Studio graph: ticker resolution and a scripted handle path. No OpenAI call."""

from datetime import date

from agent.contract import Citation, Gap, Result
from agent.graph import quant_graph as quant_graph_module
from ask_quant import tickers_for


def test_tickers_for_resolves_stocks_etfs_and_exact_case_symbols():
    assert "KO" in tickers_for("What is Coca-Cola's year-to-date return?")
    assert tickers_for("Volatility of a 60/40 SPY/TLT portfolio") == ("SPY", "TLT")
    assert "Gold" in tickers_for("What is Gold's 1y return?")
    assert "GLD" not in tickers_for("What is Gold's 1y return?")  # case-exact; Gold ≠ GLD


def test_quant_graph_node_passes_resolved_tickers_and_keeps_rows(monkeypatch):
    calls = []

    def fake_handle(request, snapshot=None, *, model=None):
        calls.append(request)
        return Result(
            text="KO ytd return is 12.34%.",
            rows=({"ticker": "KO", "metric": "total_return", "display": "12.34%", "found": True},),
            passages=(),
            citations=(Citation(source="price", ticker="KO", date="2026-11-10", id="quant-snapshot"),),
            gaps=(),
        )

    monkeypatch.setattr(quant_graph_module, "handle", fake_handle)
    state = quant_graph_module.run_quant({"question": "What is KO's year-to-date return?"})
    assert calls[0].tickers == ("KO",)
    assert calls[0].as_of == date.today().isoformat()
    assert state["tickers"] == ["KO"]
    assert state["text"].startswith("KO ytd")
    assert state["rows"][0]["display"] == "12.34%"
    assert state["citations"][0]["source"] == "price"
    assert state["gaps"] == []


def test_quant_graph_preserves_the_user_as_of_cutoff(monkeypatch):
    calls = []

    def fake_handle(request, snapshot=None, *, model=None):
        calls.append(request)
        return Result("answer", (), (), (), ())

    monkeypatch.setattr(quant_graph_module, "handle", fake_handle)
    quant_graph_module.run_quant({"question": "KO return", "as_of": "2026-11-10"})
    assert calls[0].as_of == "2026-11-10"


def test_quant_graph_reports_a_weights_gap_from_the_handler(monkeypatch):
    def fake_handle(request, snapshot=None, *, model=None):
        return Result(
            text="I need the portfolio weights.",
            rows=(),
            passages=(),
            citations=(),
            gaps=(Gap("user_input", "weights"),),
        )

    monkeypatch.setattr(quant_graph_module, "handle", fake_handle)
    state = quant_graph_module.run_quant({"question": "Is my SPY and QQQ portfolio risky?"})
    assert state["tickers"] == ["SPY", "QQQ"]
    assert state["gaps"] == [{"kind": "user_input", "name": "weights"}]


def test_compiled_quant_graph_is_importable():
    assert quant_graph_module.quant_graph is not None
