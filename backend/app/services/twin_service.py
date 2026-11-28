"""Build a labelled financial snapshot without mixing account types or currencies."""

from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable

from ai.simulation.monte_carlo import MonteCarloConfig, run_monte_carlo

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _money(value: object) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError("Financial snapshot values must be finite.")
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _transaction_date(value: object) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def calculate_runway(
    cash_balance: Decimal | int | str,
    transactions: Iterable[Any],
    *,
    as_of: date,
    lookback_days: int = 90,
) -> dict[str, object]:
    """Estimate runway from labelled cash and recent observed spending only."""
    if lookback_days < 1:
        raise ValueError("lookback_days must be positive.")
    cash = _money(cash_balance)
    if cash < 0:
        raise ValueError("cash_balance must be non-negative.")
    start = as_of - timedelta(days=lookback_days - 1)
    expenses = ZERO
    for transaction in transactions:
        day = _transaction_date(transaction.date)
        amount = _money(transaction.amount)
        if start <= day <= as_of and amount > 0:
            expenses += amount
    monthly_burn = (expenses / Decimal(lookback_days) * Decimal("30.4375")).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    months = (
        (cash / monthly_burn).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        if monthly_burn
        else None
    )
    return {
        "cash_amount": cash,
        "cash_label": "persistent paper account cash",
        "monthly_expenses_estimate": monthly_burn,
        "monthly_expenses_period_days": lookback_days,
        "estimated_months": months,
        "as_of_date": as_of,
        "status": "ESTIMATE" if monthly_burn else "INSUFFICIENT_SPENDING_HISTORY",
    }


class TwinService:
    """Orchestrate owner-scoped sources; keep reported values separately labelled."""

    def __init__(self, portfolio_source: Any, paper_source: Any, spending_source: Any) -> None:
        self.portfolio_source = portfolio_source
        self.paper_source = paper_source
        self.spending_source = spending_source

    @staticmethod
    def simulate_what_if(
        *,
        initial_value: float,
        annualized_return: float,
        annualized_volatility: float,
        horizon_months: int,
        num_paths: int,
        seed: int,
        currency: str,
        events: Iterable[dict[str, object]],
    ) -> dict[str, object]:
        """Compare baseline and event-adjusted Monte Carlo projections.

        Future one-time event cash flows are converted to present-value
        equivalents using the assumed continuous return, then included in the
        scenario principal. The result is an educational approximation, not a
        pathwise cash-flow forecast.
        """
        if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha():
            raise ValueError("currency must be a three-letter code.")
        if horizon_months < 1:
            raise ValueError("horizon_months must be positive.")
        if seed < 0:
            raise ValueError("seed must be non-negative.")
        if num_paths < 1 or num_paths * (horizon_months + 1) > 10_000_000:
            raise ValueError("simulation workload is outside the supported limit.")
        if not math.isfinite(initial_value) or initial_value <= 0:
            raise ValueError("initial_value must be finite and positive.")
        if not math.isfinite(annualized_return) or not math.isfinite(annualized_volatility):
            raise ValueError("return and volatility must be finite.")
        if abs(annualized_return) > 20 or annualized_volatility > 20:
            raise ValueError("return or volatility exceeds the supported model bounds.")
        if annualized_volatility < 0:
            raise ValueError("annualized_volatility must be non-negative.")

        years = horizon_months / 12
        normalized_events: list[dict[str, object]] = []
        adjustment = 0.0
        for event in events:
            month = event.get("month")
            amount = event.get("amount")
            label = event.get("label")
            if (
                isinstance(month, bool)
                or not isinstance(month, int)
                or not 1 <= month <= horizon_months
            ):
                raise ValueError("each event month must be within the simulation horizon.")
            if isinstance(amount, bool) or not isinstance(amount, (float, int)):
                raise ValueError("each event amount must be numeric.")
            amount_value = float(amount)
            if not math.isfinite(amount_value):
                raise ValueError("each event amount must be finite.")
            try:
                present_value = amount_value * math.exp(-annualized_return * month / 12)
            except OverflowError as exc:
                raise ValueError("life event amount exceeds supported numerical bounds.") from exc
            if not math.isfinite(present_value):
                raise ValueError("life event amount exceeds supported numerical bounds.")
            adjustment += present_value
            if not math.isfinite(adjustment):
                raise ValueError("combined life event adjustments exceed supported bounds.")
            normalized_events.append(
                {
                    "label": str(label),
                    "month": month,
                    "amount": round(amount_value, 2),
                    "currency": currency.upper(),
                    "present_value_adjustment": round(present_value, 2),
                }
            )

        scenario_initial = initial_value + adjustment
        if not math.isfinite(scenario_initial) or scenario_initial <= 0:
            raise ValueError("life events reduce the scenario starting value to zero or below.")

        common = {
            "annualized_return": annualized_return,
            "annualized_volatility": annualized_volatility,
            "time_horizon_years": years,
            "num_paths": num_paths,
            "steps_per_year": 12,
            "seed": seed,
        }
        baseline = run_monte_carlo(MonteCarloConfig(initial_value=initial_value, **common))
        scenario = run_monte_carlo(MonteCarloConfig(initial_value=scenario_initial, **common))

        def summarize(result: Any) -> dict[str, object]:
            return {
                "initial_value": result.config.initial_value,
                "mean_final_value": result.mean_final_value,
                "median_final_value": result.median_final_value,
                "percentiles": result.percentiles,
                "probability_of_loss": result.probability_of_loss,
                "percentile_trajectories": result.percentile_trajectories,
            }

        return {
            "status": "SIMULATED",
            "currency": currency.upper(),
            "seed": seed,
            "horizon_months": horizon_months,
            "baseline": summarize(baseline),
            "scenario": summarize(scenario),
            "scenario_minus_baseline_mean": scenario.mean_final_value - baseline.mean_final_value,
            "events": normalized_events,
            "assumptions": [
                "Monte Carlo paths use the seeded GBM engine with constant return and volatility.",
                "Each future one-time event is represented by a present-value adjustment "
                "to initial value.",
                "This approximation does not model event-specific cash-flow timing "
                "along each simulated path.",
                "Outputs are hypothetical and do not constitute financial advice or a guarantee.",
            ],
            "disclaimer": scenario.disclaimer,
        }

    async def snapshot(self, user_id: str, *, as_of: date | None = None) -> dict[str, object]:
        if not isinstance(user_id, str) or not user_id.strip():
            raise ValueError("user_id is required.")
        today = as_of or date.today()
        portfolios = await self.portfolio_source.list_portfolios(user_id)
        paper = self.paper_source.get_account(user_id)
        transactions = self.spending_source.list_transactions(user_id)

        manual_by_currency: dict[str, Decimal] = {}
        for portfolio in portfolios:
            currency = portfolio.currency.upper()
            manual_by_currency[currency] = manual_by_currency.get(currency, ZERO) + _money(
                portfolio.total_value
            )

        figures = [
            {
                "label": "manual investment assets",
                "source": "manual_portfolios",
                "currency": currency,
                "amount": amount.quantize(CENT),
                "kind": "assets",
            }
            for currency, amount in sorted(manual_by_currency.items())
        ]
        figures.append(
            {
                "label": "paper account equity (cash plus paper positions)",
                "source": "paper_account",
                "currency": str(paper.get("currency", "USD")).upper(),
                "amount": _money(paper["total_equity"]),
                "kind": "simulated_assets",
            }
        )
        return {
            "as_of_date": today,
            "figures": figures,
            "combined_net_worth": None,
            "combined_net_worth_note": (
                "Not calculated: source figures are separate, currencies may differ, "
                "and liabilities are not recorded."
            ),
            "runway": calculate_runway(paper["cash_balance"], transactions, as_of=today),
            "liabilities": {
                "reported_amount": None,
                "currency": None,
                "items": [],
                "complete": False,
                "note": "Liability records are not available in the current data model.",
            },
            "excluded_sources": [
                {
                    "source": "legacy_shared_simulation",
                    "reason": "The legacy in-memory demo account is shared and has no owner scope.",
                }
            ],
        }


__all__ = ["TwinService", "calculate_runway"]
