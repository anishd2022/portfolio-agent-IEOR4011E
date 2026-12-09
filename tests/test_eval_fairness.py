"""Fairness fixes after the Round 2 audit (Dec 9 fairness audit). No API calls."""

from __future__ import annotations

import os

import pytest

from agent import loop
from agent.loop import ModelTurn, ScriptedModel, ToolCall


# ---------------------------------------------------------------- model settings (F-3)

def test_component_model_override_is_honoured(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("VALIDATOR_MODEL", "other-model")
    monkeypatch.setenv("VALIDATOR_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("VALIDATOR_API_KEY_ENV", "OTHER_KEY")
    monkeypatch.setenv("OTHER_KEY", "k2")
    chat = loop.live_model("validator")
    assert chat._model == "other-model" and not chat._responses_api
    assert loop.live_model("coordinator")._model == loop.OPENAI_MODEL


def test_one_reasoning_effort_for_every_component(monkeypatch):
    from evals import settings
    monkeypatch.setattr(loop, "_load_env", lambda *a, **k: None)
    for key in [k for k in os.environ if k.endswith("_REASONING_EFFORT")]:
        monkeypatch.delenv(key)
    settings.apply("none")
    described = settings.describe()
    assert {c["reasoning_effort"] for c in described.values()} == {"none"}  # the compiler no longer differs
    settings.apply("medium")
    assert {c["reasoning_effort"] for c in settings.describe().values()} == {"medium"}


def test_component_effort_that_differs_is_refused(monkeypatch):
    from evals import settings
    monkeypatch.setattr(loop, "_load_env", lambda *a, **k: None)
    monkeypatch.setenv("COMPILER_REASONING_EFFORT", "low")
    with pytest.raises(SystemExit):
        settings.apply("none")


# ---------------------------------------------------------------- configs

def test_revision_cap_variants():
    from evals.configs import CONFIGS
    assert CONFIGS["C2"].get("max_revisions") is None  # the graph's default cap
    from agent.graph.state import MAX_REVISIONS
    assert MAX_REVISIONS == 2
    assert CONFIGS["C2R1"]["max_revisions"] == 1 and CONFIGS["C5"]["max_revisions"] == 0
    assert CONFIGS["C2R1"]["env"] == CONFIGS["C2"]["env"] == CONFIGS["C5"]["env"]
    assert CONFIGS["B"]["number_filter"] is True and not CONFIGS["A"].get("number_filter")


def test_c2r1_sets_the_cap_and_restores_it():
    from agent.graph import validator as validator_module
    from evals import run as runner
    before = validator_module.MAX_REVISIONS
    with runner.config_env("C2R1"):
        assert validator_module.MAX_REVISIONS == 1
    assert validator_module.MAX_REVISIONS == before


# ---------------------------------------------------------------- baseline inputs (F-1, F-4, F-6)

def test_baselines_get_the_coordinators_name_resolution():
    from evals.systems import user_message
    msg = user_message("What was Disney's net income?", "2026-11-10")
    assert "Resolved: DIS" in msg and "Unresolved: none" in msg
    assert "Resolved: none" in user_message("What was J.P. Morgan's revenue?", "2026-11-10")


def test_baselines_get_format_and_domain_rules_but_a_keeps_no_tools():
    from evals import systems
    for prompt in (systems.STANDALONE_SYSTEM, systems.STANDALONE_DATA_SYSTEM, systems.single_agent_prompt()):
        assert "(MSFT 10-K FY26)" in prompt and "do not round or convert" in prompt
        assert "Finance conventions:" in prompt and "Unresolved" in prompt
    assert "no tools" in systems.STANDALONE_SYSTEM


# ---------------------------------------------------------------- number filter (F-5)

def test_filter_drops_sentences_with_untraced_numbers():
    from evals.number_filter import filter_answer
    text = "Apple's revenue was $416.2 billion (AAPL 10-K FY25).\nMargins were about 52.3%. It filed in 2025."
    filtered, report = filter_answer(text, [{"value": 416_161_000_000}], "What was Apple's revenue? 2026-11-10")
    assert "$416.2 billion" in filtered and "52.3%" not in filtered and "2025" in filtered
    assert report == {"sentences": 3, "dropped": 1, "dropped_numbers": ["52.3"]}


def test_single_agent_keeps_raw_and_filtered_answers(monkeypatch):
    from evals import systems
    from agent.loop import Tool
    tool = Tool("get_financials", "x", {"type": "object", "properties": {}}, lambda **_: {"value": 47_061_000_000})
    monkeypatch.setattr(systems, "single_agent_tools", lambda as_of: [tool])
    model = ScriptedModel([ModelTurn((ToolCall("get_financials", {}, "c1"),), ""),
                           ModelTurn((), "KO revenue was $47.1 billion (KO 10-K FY25). Net margin was 99.9%.")])
    out = systems.run_single_agent("What was Coca-Cola's revenue?", "2026-11-10", model=model)
    assert out["answer"] == "KO revenue was $47.1 billion (KO 10-K FY25)."
    assert out["detail"]["raw_answer"].endswith("Net margin was 99.9%.")
    assert out["detail"]["number_filter"]["dropped"] == 1
    assert 47_061_000_000.0 in out["detail"]["evidence_numbers"]     # Score 3 evidence: full tool returns
    model = ScriptedModel([ModelTurn((), "Net margin was 99.9%.")])
    raw = systems.run_single_agent("q", "2026-11-10", model=model, number_filter=False)
    assert raw["answer"] == "Net margin was 99.9%."


# ---------------------------------------------------------------- ground truth (F-7)

def test_macro_change_never_spans_13_months():
    from evals import oracle
    row = oracle.macro_change("UNRATE", "2026-11-10")
    start, end = row["prior_date"], row["date"]
    assert (int(end[:4]) - int(start[:4])) * 12 + int(end[5:7]) - int(start[5:7]) == 12
    assert row["skipped_latest"] == [{"date": "2026-10-01", "missing_prior": "2025-10-01"}]
    daily = oracle.macro_change("DGS10", "2026-11-10")
    assert daily["skipped_latest"] == []  # a weekend or holiday stays within the slack
