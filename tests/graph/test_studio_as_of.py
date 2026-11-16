"""The single-agent Studio graphs replay a typed as_of, default to today, and keep whole citations."""

from datetime import date

import pytest

from agent.contract import Citation, Gap, Result
from agent.graph import fundamental_graph as fundamental_module
from agent.graph import macro_graph as macro_module
from agent.graph import quant_graph as quant_module
from agent.graph.studio import studio_as_of

GRAPHS = {
    "quant": (quant_module, "quant_graph"),
    "macro": (macro_module, "macro_graph"),
    "fundamental": (fundamental_module, "fundamental_graph"),
}


def _fake(calls):
    def handle(request):
        calls.append(request)
        return Result(
            text="answer",
            rows=({"metric": "var", "value": 0.0111},),
            passages=(),
            citations=(Citation(source="price", ticker="SPY", date="2026-11-10", id="quant-snapshot@2026-11-13",
                                form="2021-11-10..2026-11-10", period_end="2026-11-10", concept="var (historical)"),),
            gaps=(Gap("user_input", "weights"),),
        )
    return handle


@pytest.mark.parametrize("name", GRAPHS)
def test_a_typed_as_of_is_used_and_then_cleared(name, monkeypatch):
    module, attr = GRAPHS[name]
    calls = []
    monkeypatch.setattr(module, "handle", _fake(calls))
    graph = getattr(module, attr)
    state = graph.invoke({"question": "What is the VaR of 60/40 SPY/TLT?", "as_of": "2026-11-10"})
    assert calls[0].as_of == "2026-11-10"
    assert state["as_of_used"] == "2026-11-10"
    assert state["as_of"] is None


@pytest.mark.parametrize("name", GRAPHS)
def test_no_as_of_means_today(name, monkeypatch):
    module, attr = GRAPHS[name]
    calls = []
    monkeypatch.setattr(module, "handle", _fake(calls))
    state = getattr(module, attr).invoke({"question": "What is the VaR of 60/40 SPY/TLT?"})
    assert calls[0].as_of == date.today().isoformat() == state["as_of_used"]


@pytest.mark.parametrize("name", GRAPHS)
def test_every_citation_field_is_kept(name, monkeypatch):
    module, attr = GRAPHS[name]
    monkeypatch.setattr(module, "handle", _fake([]))
    state = getattr(module, attr).invoke({"question": "q", "as_of": "2026-11-10"})
    citation = state["citations"][0]
    assert citation["form"] == "2021-11-10..2026-11-10"  # Quant's window
    assert citation["concept"] == "var (historical)"     # Quant's metric
    assert state["gaps"] == [{"kind": "user_input", "name": "weights"}]


def test_a_bad_date_is_refused_with_a_clear_message():
    with pytest.raises(ValueError, match="as_of must be a date like 2026-11-10"):
        studio_as_of({"as_of": "10/11/2026"})
    assert studio_as_of({"as_of": ""}) == date.today().isoformat()
