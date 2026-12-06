import pandas as pd
import pytest

from agent.quant.tools.rate_validation import evaluate_rate_sensitivity


def test_rolling_validation_is_chronological_and_compares_fixed_baselines(
    snapshot, rate_macro_snapshot
):
    result = evaluate_rate_sensitivity(
        ["AAA"], as_of="2024-12-31", snapshot=snapshot,
        macro_snapshot=rate_macro_snapshot, test_weeks=30,
    )

    assert result["test_weeks"] == 30
    assert result["start"] < result["test_start"] <= result["test_end"]
    assert result["baselines"] == ["zero_return", "training_mean", "dgs10_ols"]
    assert result["rules"]["minimum_training_weeks"] == 104
    assert len(result["predictions"]) == 30
    assert all(pd.Timestamp(row["train_end"]) < pd.Timestamp(row["date"])
               for row in result["predictions"])
    assert all(row["training_weeks"] >= 104 for row in result["predictions"])
    metrics = result["performance"]["AAA"]
    assert set(metrics) == {"zero_return", "training_mean", "dgs10_ols"}
    assert all(metrics[baseline]["mae"] >= 0 and metrics[baseline]["rmse"] >= 0 for baseline in metrics)


def test_stability_reports_rolling_beta_windows_and_a_predeclared_flag(
    snapshot, rate_macro_snapshot
):
    result = evaluate_rate_sensitivity(
        ["AAA"], as_of="2024-12-31", snapshot=snapshot,
        macro_snapshot=rate_macro_snapshot, test_weeks=30,
    )
    stability = result["stability"]["AAA"]
    assert set(stability["windows"]) == {"2y", "3y", "5y"}
    assert all(row["n_obs"] >= 104 for rows in stability["windows"].values()
               for row in rows["estimates"])
    assert stability["stability_flag"] in {True, False, None}
    assert "flag if beta changes sign" in result["rules"]["stability_flag"]


def test_validation_refuses_a_short_dataset(snapshot, rate_macro_snapshot):
    with pytest.raises(ValueError, match="Need at least"):
        evaluate_rate_sensitivity(
            ["AAA"], as_of="2020-06-30", snapshot=snapshot,
            macro_snapshot=rate_macro_snapshot, test_weeks=52,
        )


def test_validation_does_not_label_a_partial_week_after_as_of(snapshot, rate_macro_snapshot):
    result = evaluate_rate_sensitivity(
        ["AAA"], as_of="2024-12-24", snapshot=snapshot,
        macro_snapshot=rate_macro_snapshot, test_weeks=30,
    )
    assert result["end"] <= "2024-12-24"
    assert result["test_end"] <= "2024-12-24"
