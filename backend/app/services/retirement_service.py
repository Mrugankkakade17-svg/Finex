"""Deterministic retirement projection and saved-plan application service."""

from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import uuid4

from app.repositories.retirement_repository import RetirementRepository, retirement_repository
from app.schemas.retirement import (
    RetirementCalculation,
    RetirementPlanCreateRequest,
    RetirementPlanResponse,
    utc_now,
)

CENT = Decimal("0.01")


class RetirementService:
    def __init__(self, repository: RetirementRepository | None = None) -> None:
        self.repository = repository or retirement_repository

    @staticmethod
    def calculate(inputs: RetirementPlanCreateRequest) -> RetirementCalculation:
        years = inputs.retirement_age - inputs.current_age
        retirement_years = inputs.life_expectancy - inputs.retirement_age
        with localcontext() as context:
            context.prec = 34
            monthly_rate = inputs.expected_annual_return_pct / Decimal("1200")
            balance = inputs.current_corpus
            for _ in range(years * 12):
                balance = (balance + inputs.monthly_contribution) * (Decimal("1") + monthly_rate)
            expense_factor = (Decimal("1") + inputs.inflation_pct / Decimal("100")) ** years
            monthly_expenses = (inputs.monthly_expenses * expense_factor).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            annual_expenses = (monthly_expenses * Decimal("12")).quantize(CENT)
            withdrawal_rate = inputs.withdrawal_rate_pct / Decimal("100")
            required = (annual_expenses / withdrawal_rate).quantize(CENT, rounding=ROUND_HALF_UP)
            funded_ratio = (
                (balance / required) * Decimal("100") if required else Decimal("0")
            ).quantize(CENT, rounding=ROUND_HALF_UP)
        return RetirementCalculation(
            years_to_retirement=years,
            retirement_years=retirement_years,
            projected_corpus=balance.quantize(CENT, rounding=ROUND_HALF_UP),
            monthly_expenses_at_retirement=monthly_expenses,
            annual_expenses_at_retirement=annual_expenses,
            required_corpus=required,
            funded_ratio_pct=funded_ratio,
            assumptions=[
                "Monthly contributions are added at the beginning of each month.",
                "Returns and inflation remain constant over the projection period.",
                "Required corpus uses the selected initial withdrawal rate; taxes, fees, and "
                "market volatility are excluded.",
            ],
        )

    def create(self, user_id: str, request: RetirementPlanCreateRequest) -> RetirementPlanResponse:
        if request.retirement_age <= request.current_age:
            raise ValueError("Retirement age must be greater than current age.")
        response = RetirementPlanResponse(
            plan_id=f"ret-{uuid4().hex}",
            title=request.title,
            inputs=request,
            calculation=self.calculate(request),
            created_at=utc_now(),
        )
        return self.repository.create(user_id, response)

    def list(self, user_id: str) -> list[RetirementPlanResponse]:
        return self.repository.list(user_id)

    def get(self, user_id: str, plan_id: str) -> RetirementPlanResponse | None:
        return self.repository.get(user_id, plan_id)

    def delete(self, user_id: str, plan_id: str) -> bool:
        return self.repository.delete(user_id, plan_id)


retirement_service = RetirementService()
