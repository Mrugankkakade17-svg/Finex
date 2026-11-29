"""Request and response contracts for saved retirement plans."""

from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator


class RetirementPlanCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    current_age: int = Field(ge=18, le=100)
    retirement_age: int = Field(ge=19, le=100)
    life_expectancy: int = Field(default=90, ge=60, le=120)
    current_corpus: Decimal = Field(default=Decimal("0"), ge=0)
    monthly_contribution: Decimal = Field(default=Decimal("0"), ge=0)
    monthly_expenses: Decimal = Field(ge=Decimal("0.01"))
    expected_annual_return_pct: Decimal = Field(ge=0, le=30)
    inflation_pct: Decimal = Field(ge=0, le=20)
    withdrawal_rate_pct: Decimal = Field(default=Decimal("4"), gt=0, le=10)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title must not be blank.")
        return value

    @field_validator(
        "current_corpus",
        "monthly_contribution",
        "monthly_expenses",
        "expected_annual_return_pct",
        "inflation_pct",
        "withdrawal_rate_pct",
    )
    @classmethod
    def finite_decimal(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("Values must be finite decimals.")
        return value

    @field_validator("current_corpus", "monthly_contribution", "monthly_expenses")
    @classmethod
    def monetary_precision(cls, value: Decimal) -> Decimal:
        exponent = value.normalize().as_tuple().exponent
        if isinstance(exponent, int) and exponent < -2:
            raise ValueError("Monetary values must have at most 2 decimal places.")
        return value

    @model_validator(mode="after")
    def valid_age_range(self) -> "RetirementPlanCreateRequest":
        if self.retirement_age <= self.current_age:
            raise ValueError("Retirement age must be greater than current age.")
        if self.life_expectancy <= self.retirement_age:
            raise ValueError("Life expectancy must be greater than retirement age.")
        return self


class RetirementCalculation(BaseModel):
    years_to_retirement: int
    retirement_years: int
    projected_corpus: Decimal
    monthly_expenses_at_retirement: Decimal
    annual_expenses_at_retirement: Decimal
    required_corpus: Decimal
    funded_ratio_pct: Decimal
    assumptions: list[str]


class RetirementPlanResponse(BaseModel):
    plan_id: str
    title: str
    inputs: RetirementPlanCreateRequest
    calculation: RetirementCalculation
    created_at: datetime


class RetirementPlanDeleteResponse(BaseModel):
    plan_id: str
    deleted: bool


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
