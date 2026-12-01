"""Authenticated, owner-scoped digital-twin summary endpoint."""

import math
from datetime import date
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth.principal import Principal, get_current_principal
from app.config.settings import get_settings
from app.core.responses import APIResponse
from app.repositories.paper_trading_repository import PostgresPaperTradingRepository
from app.repositories.spending_repository import spending_repository
from app.services.market_service import market_service
from app.services.paper_trading_service import PaperTradingService
from app.services.portfolio_service import portfolio_service
from app.services.twin_service import TwinService


class LifeEventInput(BaseModel):
    """One future one-time cash event, in the scenario currency."""

    model_config = ConfigDict(extra="forbid", strict=True)

    label: str = Field(min_length=1, max_length=80)
    month: int = Field(ge=1, le=1200)
    amount: float = Field(description="Positive for an inflow; negative for an expense.")

    @field_validator("amount")
    @classmethod
    def amount_is_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("amount must be finite")
        return value


class WhatIfRequest(BaseModel):
    """Inputs for a non-persistent, explicitly labelled financial scenario."""

    model_config = ConfigDict(extra="forbid", strict=True)

    initial_value: float = Field(gt=0)
    annualized_return: float = Field(ge=-20, le=20)
    annualized_volatility: float = Field(ge=0, le=20)
    horizon_months: int = Field(ge=1, le=1200)
    num_paths: int = Field(default=1000, ge=1, le=50_000)
    seed: int = Field(ge=0, le=9_223_372_036_854_775_806)
    currency: str = Field(min_length=3, max_length=3, pattern="^[A-Za-z]{3}$")
    events: list[LifeEventInput] = Field(default_factory=list, max_length=25)

    @field_validator("initial_value", "annualized_return", "annualized_volatility")
    @classmethod
    def values_are_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("numeric scenario inputs must be finite")
        return value

    @model_validator(mode="after")
    def workload_is_bounded(self) -> "WhatIfRequest":
        if self.num_paths * (self.horizon_months + 1) > 10_000_000:
            raise ValueError("simulation workload exceeds the supported limit")
        if any(event.month > self.horizon_months for event in self.events):
            raise ValueError("event month must not exceed horizon_months")
        return self


router = APIRouter(
    prefix="/api/v1/twin",
    tags=["Sprint 4 - Digital Twin"],
    dependencies=[Depends(get_current_principal)],
)


def get_twin_service() -> TwinService:
    settings = get_settings()
    return TwinService(
        portfolio_source=portfolio_service,
        paper_source=PaperTradingService(
            repository=PostgresPaperTradingRepository(settings),
            quotes=market_service,
            settings=settings,
        ),
        spending_source=spending_repository,
    )


@router.get("", summary="Get labelled net-worth figures, runway, and liabilities")
async def get_twin(
    request: Request,
    as_of_date: date | None = Query(
        default=None, description="Optional ISO reference date (YYYY-MM-DD)."
    ),
    principal: Principal = Depends(get_current_principal),
    service: TwinService = Depends(get_twin_service),
):
    """Return separate source-labelled values for the authenticated user."""
    data = await service.snapshot(principal.user_id, as_of=as_of_date)
    return APIResponse.success(
        message="Digital twin snapshot retrieved",
        data=jsonable_encoder(data, custom_encoder={Decimal: str}),
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


@router.post("/what-if", summary="Simulate a what-if scenario with future life events")
async def simulate_what_if(
    payload: WhatIfRequest,
    request: Request,
    service: TwinService = Depends(get_twin_service),
):
    """Return seeded hypothetical projections; no scenario is persisted."""
    try:
        data = service.simulate_what_if(
            initial_value=payload.initial_value,
            annualized_return=payload.annualized_return,
            annualized_volatility=payload.annualized_volatility,
            horizon_months=payload.horizon_months,
            num_paths=payload.num_paths,
            seed=payload.seed,
            currency=payload.currency,
            events=[event.model_dump() for event in payload.events],
        )
    except ValueError as exc:
        return APIResponse.error(
            message=str(exc),
            error_code="INVALID_WHAT_IF_SCENARIO",
            status_code=422,
            correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        )
    return APIResponse.success(
        message="What-if scenario simulated",
        data=jsonable_encoder(data),
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="SIMULATED",
    )
