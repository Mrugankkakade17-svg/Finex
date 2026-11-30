"""Deterministic, user-scoped monthly spending anomaly detection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Protocol

from app.repositories.spending_repository import spending_repository
from app.schemas.sprint5_privacy_spending import SpendingTransaction

_ROBUST_Z_MULTIPLIER = Decimal("0.6745")
_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class SpendingAnomaly:
    """One category's current-month spend compared with its prior monthly history."""

    category: str
    period: str
    observed_amount: Decimal
    baseline_median: Decimal
    median_absolute_deviation: Decimal
    robust_z_score: Decimal | None
    is_anomaly: bool
    baseline_months: int


class SpendingTransactionSource(Protocol):
    """Owner-scoped transaction source used by the detector."""

    def list_transactions(self, user_id: str) -> list[SpendingTransaction]: ...


def _month(value: str) -> tuple[int, int]:
    try:
        parsed = date.fromisoformat(f"{value}-01")
    except (TypeError, ValueError) as exc:
        raise ValueError("period_month must use YYYY-MM format") from exc
    if parsed.strftime("%Y-%m") != value:
        raise ValueError("period_month must use YYYY-MM format")
    return parsed.year, parsed.month


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    absolute = year * 12 + month - 1 + offset
    return absolute // 12, absolute % 12 + 1


def _money(value: Decimal | int | float | str) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("transaction amounts must be valid decimals") from exc
    if not amount.is_finite():
        raise ValueError("transaction amounts must be finite")
    return amount.quantize(_CENT)


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return ((ordered[middle - 1] + ordered[middle]) / 2).quantize(_CENT)


def detect_spending_anomalies(
    transactions: list[SpendingTransaction] | tuple[SpendingTransaction, ...],
    *,
    period_month: str | None = None,
    lookback_months: int = 6,
    min_baseline_months: int = 3,
    threshold: Decimal | int | float | str = Decimal("3.5"),
) -> tuple[SpendingAnomaly, ...]:
    """Compare category spend in one month with prior monthly totals.

    The modified z-score is ``0.6745 * (observed - median) / MAD``. Months with
    no spend count as zero. When the baseline MAD is zero, a different observed
    value is flagged while its score remains ``None`` (the score is undefined).
    Credits and zero-value transactions do not count as spending.
    """
    if (
        isinstance(lookback_months, bool)
        or not isinstance(lookback_months, int)
        or lookback_months < 1
    ):
        raise ValueError("lookback_months must be a positive integer")
    if (
        isinstance(min_baseline_months, bool)
        or not isinstance(min_baseline_months, int)
        or not 1 <= min_baseline_months <= lookback_months
    ):
        raise ValueError("min_baseline_months must be between 1 and lookback_months")
    try:
        threshold_value = Decimal(str(threshold))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("threshold must be a positive finite number") from exc
    if not threshold_value.is_finite() or threshold_value <= 0:
        raise ValueError("threshold must be a positive finite number")

    monthly: dict[tuple[str, str], Decimal] = {}
    latest: tuple[int, int] | None = None
    earliest: tuple[int, int] | None = None
    for transaction in transactions:
        try:
            day = date.fromisoformat(transaction.date)
        except (TypeError, ValueError) as exc:
            raise ValueError("transaction date must be an ISO date (YYYY-MM-DD)") from exc
        key_month = (day.year, day.month)
        latest = max(latest, key_month) if latest is not None else key_month
        earliest = min(earliest, key_month) if earliest is not None else key_month
        amount = _money(transaction.amount)
        if amount <= 0:
            continue
        category = transaction.category.strip() or "Uncategorized"
        month_key = (f"{day.year:04d}-{day.month:02d}", category)
        monthly[month_key] = monthly.get(month_key, Decimal("0.00")) + amount

    if period_month is None:
        if latest is None:
            return ()
        target_year, target_month = latest
        period = f"{target_year:04d}-{target_month:02d}"
    else:
        target_year, target_month = _month(period_month)
        period = period_month

    history_months = [
        _shift_month(target_year, target_month, -offset) for offset in range(lookback_months, 0, -1)
    ]
    if earliest is not None:
        history_months = [month for month in history_months if month >= earliest]
    categories = sorted(
        {
            category
            for (month, category), amount in monthly.items()
            if month == period and amount > 0
        },
        key=str.casefold,
    )
    anomalies: list[SpendingAnomaly] = []
    for category in categories:
        history = [
            monthly.get((f"{year:04d}-{month:02d}", category), Decimal("0.00"))
            for year, month in history_months
        ]
        median = _median(history) if history else Decimal("0.00")
        deviations = [abs(value - median) for value in history]
        mad = _median(deviations) if deviations else Decimal("0.00")
        observed = monthly[(period, category)].quantize(_CENT)
        if len(history) < min_baseline_months:
            score = None
            is_anomaly = False
        elif mad == 0:
            score = None
            is_anomaly = observed != median
        else:
            score = (_ROBUST_Z_MULTIPLIER * (observed - median) / mad).quantize(Decimal("0.0001"))
            is_anomaly = abs(score) > threshold_value
        anomalies.append(
            SpendingAnomaly(
                category=category,
                period=period,
                observed_amount=observed,
                baseline_median=median,
                median_absolute_deviation=mad,
                robust_z_score=score,
                is_anomaly=is_anomaly,
                baseline_months=len(history),
            )
        )
    return tuple(anomalies)


def get_spending_anomalies(
    user_id: str,
    *,
    period_month: str | None = None,
    lookback_months: int = 6,
    min_baseline_months: int = 3,
    threshold: Decimal | int | float | str = Decimal("3.5"),
    repository: SpendingTransactionSource | None = None,
) -> tuple[SpendingAnomaly, ...]:
    """Detect anomalies using only transactions returned for the authenticated user."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id is required")
    source = repository or spending_repository
    return detect_spending_anomalies(
        source.list_transactions(user_id),
        period_month=period_month,
        lookback_months=lookback_months,
        min_baseline_months=min_baseline_months,
        threshold=threshold,
    )


__all__ = ["SpendingAnomaly", "detect_spending_anomalies", "get_spending_anomalies"]
