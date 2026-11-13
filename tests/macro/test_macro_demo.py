"""The no-key Macro demo runs the real handle path end to end."""

from demos.macro_demo import build_demo_snapshot, run_demo


def test_demo_runs_all_cases_and_scrubs_invented_number(tmp_path):
    build_demo_snapshot(tmp_path)
    summaries = run_demo(tmp_path)
    assert len(summaries) == 5
    assert "99.99 [unverified]" in summaries[0]["answer"]
    assert summaries[0]["citations"][0]["source"] == "fred"
    assert {citation["ticker"] for citation in summaries[1]["citations"]} == {
        "DGS10",
        "DGS2",
    }
    assert summaries[2]["rows"][0]["metric"] == "yoy_change"
    assert summaries[3]["rows"][0]["metric"] == "qoq_annualized_change"
    assert summaries[4]["gaps"] == [
        {"kind": "portfolio_math", "name": "rate-shock VaR"}
    ]

