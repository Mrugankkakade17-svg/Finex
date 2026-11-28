"""Request, response, and calculation contracts for FinEx Retirement Planning (S4-LI01).

Implements:
- Quantitative retirement projection contracts
- Fisher inflation and real return contracts
- Age-based and risk-based glidepath allocation contracts
- Dated regulatory scheme parameters resolution contracts
- Monte Carlo stochastic trajectory contracts
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


class RetirementRiskCategory(str, Enum):
    """Canonical risk categories aligned with S3-LI01 suitability engine."""

    CONSERVATIVE = "CONSERVATIVE"
    MODERATE = "MODERATE"
    AGGRESSIVE = "AGGRESSIVE"


class GlidepathStep(BaseModel):
    """Asset class target weights at a specific age along the retirement glidepath."""

    model_config = ConfigDict(extra="forbid")

    age: int = Field(..., ge=18, le=120, description="Age in years.")
    equity_weight: Decimal = Field(..., ge=Decimal("0.0"), le=Decimal("1.0"))
    debt_weight: Decimal = Field(..., ge=Decimal("0.0"), le=Decimal("1.0"))
    cash_weight: Decimal = Field(..., ge=Decimal("0.0"), le=Decimal("1.0"))
    phase: Literal["ACCUMULATION", "RETIREMENT"] = Field(..., description="Lifecycle phase.")


class DatedParameterInfo(BaseModel):
    """Resolved dated regulatory or scheme parameter with complete provenance."""

    model_config = ConfigDict(extra="forbid")

    scheme_id: str
    parameter_name: str
    value: Decimal
    unit: str
    category: str
    effective_from: str
    effective_to: Optional[str] = None
    source_name: str
    source_url: str
    notes: Optional[str] = None


class RetirementSimulationSummary(BaseModel):
    """Stochastic Monte Carlo wealth and depletion distribution from S4-MI01."""

    model_config = ConfigDict(extra="forbid")

    initial_corpus: float
    time_horizon_years: float
    num_paths: int
    seed: int
    mean_terminal_corpus: float
    median_terminal_corpus: float
    probability_of_depletion: float
    percentiles: Dict[str, float]
    disclaimer: str


class MonthlyCashflowEntry(BaseModel):
    """Monthly projection entry during accumulation or decumulation."""

    month: int
    age: int
    starting_balance: Decimal
    contribution_or_withdrawal: Decimal
    investment_growth: Decimal
    ending_balance: Decimal
    phase: Literal["ACCUMULATION", "RETIREMENT"]


class RetirementPlanCreateRequest(BaseModel):
    """Input parameters for a retirement corpus and withdrawal projection."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="My Retirement Plan", min_length=1, max_length=100)
    current_age: int = Field(ge=18, le=100, description="Current age in completed years.")
    retirement_age: int = Field(ge=19, le=100, description="Target retirement age.")
    life_expectancy: int = Field(default=90, ge=60, le=120, description="Planning horizon age.")
    current_corpus: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), description="Existing accumulated corpus."
    )
    monthly_contribution: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0.00"), description="Planned monthly savings."
    )
    monthly_expenses: Decimal = Field(
        gt=Decimal("0.00"), description="Current living expenses per month."
    )
    expected_annual_return_pct: Decimal = Field(
        ge=Decimal("0.00"), le=Decimal("30.00"), description="Nominal return p.a. (%)"
    )
    inflation_pct: Decimal = Field(
        ge=Decimal("0.00"), le=Decimal("20.00"), description="Expected inflation p.a. (%)"
    )
    withdrawal_rate_pct: Decimal = Field(
        default=Decimal("4.00"),
        gt=Decimal("0.00"),
        le=Decimal("10.00"),
        description="Initial withdrawal rate (SWR %).",
    )
    risk_category: Optional[RetirementRiskCategory] = Field(
        default=None, description="Risk tolerance category for glidepath derivation."
    )
    as_of_date: Optional[date] = Field(
        default=None, description="Valuation reference date for dated scheme parameters."
    )
    run_monte_carlo: bool = Field(
        default=False, description="Whether to execute seeded S4-MI01 Monte Carlo distribution."
    )
    monte_carlo_seed: Optional[int] = Field(
        default=42,
        ge=0,
        le=9_223_372_036_854_775_806,
        description="Random seed for deterministic simulation.",
    )
    monte_carlo_volatility_pct: Optional[Decimal] = Field(
        default=Decimal("12.00"),
        ge=Decimal("0.00"),
        le=Decimal("50.00"),
        description="Annualized portfolio volatility for simulation.",
    )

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
            raise ValueError("Numeric inputs must be finite numbers.")
        return value

    @model_validator(mode="after")
    def valid_age_range(self) -> "RetirementPlanCreateRequest":
        if self.retirement_age <= self.current_age:
            raise ValueError("Retirement age must be greater than current age.")
        if self.life_expectancy <= self.retirement_age:
            raise ValueError("Life expectancy must be greater than retirement age.")
        return self


class RetirementCalculation(BaseModel):
    """Detailed deterministic mathematical output of the retirement calculation."""

    model_config = ConfigDict(extra="forbid")

    years_to_retirement: int
    retirement_years: int
    projected_corpus: Decimal
    monthly_expenses_at_retirement: Decimal
    annual_expenses_at_retirement: Decimal
    required_corpus: Decimal
    funded_ratio_pct: Decimal
    assumptions: List[str]

    # Enhanced S4-LI01 quantitative fields
    real_return_pct: Optional[Decimal] = None
    annual_depletion_corpus: Optional[Decimal] = None
    corpus_exhaustion_age: Optional[int] = None
    corpus_exhaustion_month: Optional[int] = None
    is_exhausted: bool = False
    glidepath: Optional[List[GlidepathStep]] = None
    dated_parameters_used: Optional[List[DatedParameterInfo]] = None
    monte_carlo: Optional[RetirementSimulationSummary] = None
    disclaimer: str = (
        "For educational and illustrative purposes only. Simulated projections and mathematical "
        "models do not represent guaranteed investment outcomes, personalized investment advice, "
        "or a commitment to provide returns."
    )


class RetirementPlanResponse(BaseModel):
    """Envelope response for a saved retirement scenario."""

    model_config = ConfigDict(extra="forbid")

    plan_id: str
    title: str
    inputs: RetirementPlanCreateRequest
    calculation: RetirementCalculation
    created_at: datetime


class RetirementPlanDeleteResponse(BaseModel):
    """Response returned upon deleting a retirement plan."""

    model_config = ConfigDict(extra="forbid")

    plan_id: str
    deleted: bool


__all__ = [
    "RetirementRiskCategory",
    "GlidepathStep",
    "DatedParameterInfo",
    "RetirementSimulationSummary",
    "MonthlyCashflowEntry",
    "RetirementPlanCreateRequest",
    "RetirementCalculation",
    "RetirementPlanResponse",
    "RetirementPlanDeleteResponse",
    "utc_now",
]
