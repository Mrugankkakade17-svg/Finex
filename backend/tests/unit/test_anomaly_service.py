"""Deterministic modified z-score spending anomaly tests."""

from decimal import Decimal

import pytest

from app.schemas.sprint5_privacy_spending import SpendingTransaction
from app.services.anomaly_service import (
    detect_spending_anomalies,
    get_spending_anomalies,
)


def transaction(transaction_id: str, day: str, amount: str, category: str = "Dining"):
    return SpendingTransaction(
        transaction_id=transaction_id,
        date=day,
        amount=Decimal(amount),
        category=category,
        description_masked="MASKED MERCHANT",
    )


@pytest.fixture
def monthly_fixture() -> list[SpendingTransaction]:
    return [
        transaction(f"base-{index}", f"2026-{month:02d}-15", amount)
        for index, (month, amount) in enumerate(
            [(1, "100"), (2, "110"), (3, "100"), (4, "105"), (5, "95"), (6, "100")]
        )
    ] + [transaction("current", "2026-07-15", "200")]


def test_modified_z_score_flags_spike_against_prior_months(monthly_fixture) -> None:
    result = detect_spending_anomalies(monthly_fixture, period_month="2026-07")

    assert len(result) == 1
    anomaly = result[0]
    assert anomaly.category == "Dining"
    assert anomaly.observed_amount == Decimal("200.00")
    assert anomaly.baseline_median == Decimal("100.00")
    assert anomaly.median_absolute_deviation == Decimal("2.50")
    assert anomaly.robust_z_score == Decimal("26.9800")
    assert anomaly.is_anomaly is True
    assert anomaly.baseline_months == 6


def test_typical_spend_is_not_flagged_and_credits_are_excluded(monthly_fixture) -> None:
    monthly_fixture[-1] = transaction("current", "2026-07-15", "110")
    monthly_fixture.append(transaction("refund", "2026-07-20", "-500"))

    result = detect_spending_anomalies(monthly_fixture, period_month="2026-07")

    assert result[0].robust_z_score == Decimal("2.6980")
    assert result[0].is_anomaly is False
    assert result[0].observed_amount == Decimal("110.00")


def test_zero_mad_flags_any_change_with_undefined_score() -> None:
    transactions = [
        transaction("history-start", "2026-01-01", "0"),
        transaction("current", "2026-04-01", "25"),
    ]

    result = detect_spending_anomalies(transactions, period_month="2026-04", lookback_months=3)

    assert result[0].baseline_median == Decimal("0.00")
    assert result[0].median_absolute_deviation == Decimal("0.00")
    assert result[0].robust_z_score is None
    assert result[0].is_anomaly is True


def test_empty_input_and_month_without_spend_return_no_anomalies() -> None:
    assert detect_spending_anomalies([]) == ()
    assert (
        detect_spending_anomalies([transaction("old", "2026-01-01", "15")], period_month="2026-02")
        == ()
    )


def test_insufficient_user_history_does_not_invent_zero_baseline_months() -> None:
    result = detect_spending_anomalies(
        [transaction("current", "2026-04-01", "25")],
        period_month="2026-04",
        lookback_months=6,
        min_baseline_months=3,
    )

    assert result[0].baseline_months == 0
    assert result[0].is_anomaly is False
    assert result[0].robust_z_score is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"period_month": "2026-13"},
        {"lookback_months": 0},
        {"lookback_months": 2, "min_baseline_months": 3},
        {"threshold": 0},
        {"threshold": "NaN"},
    ],
)
def test_invalid_detector_parameters_are_rejected(kwargs) -> None:
    with pytest.raises(ValueError):
        detect_spending_anomalies([], **kwargs)


def test_repository_is_called_with_only_the_requested_user(monthly_fixture) -> None:
    class OwnerScopedSource:
        requested_user: str | None = None

        def list_transactions(self, user_id: str) -> list[SpendingTransaction]:
            self.requested_user = user_id
            return monthly_fixture

    source = OwnerScopedSource()
    result = get_spending_anomalies("owner-a", period_month="2026-07", repository=source)

    assert source.requested_user == "owner-a"
    assert result[0].is_anomaly is True


def test_empty_user_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="user_id"):
        get_spending_anomalies(" ", repository=object())  # type: ignore[arg-type]
