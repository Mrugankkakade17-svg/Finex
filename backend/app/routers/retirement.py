"""Authenticated routes for calculating and persisting retirement plans."""

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.schemas.retirement import (
    RetirementPlanCreateRequest,
    RetirementPlanDeleteResponse,
)
from app.services.retirement_service import retirement_service

router = APIRouter(
    prefix="/api/v1/retirement/plans",
    tags=["Sprint 4 - Retirement Planning"],
    dependencies=[Depends(get_current_principal)],
)


@router.post("", summary="Calculate and save a retirement plan", status_code=201)
def create_retirement_plan(
    payload: RetirementPlanCreateRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    try:
        plan = retirement_service.create(principal.user_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return APIResponse.success(
        message="Retirement plan calculated and saved successfully",
        data=plan.model_dump(mode="json"),
        status_code=201,
        correlation_id=correlation_id,
        data_status="CACHED",
    )


@router.get("", summary="List saved retirement plans")
def list_retirement_plans(
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    plans = retirement_service.list(principal.user_id)
    return APIResponse.success(
        message="Retirement plans retrieved successfully",
        data=[plan.model_dump(mode="json") for plan in plans],
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


@router.get("/{plan_id}", summary="Retrieve a saved retirement plan")
def get_retirement_plan(
    plan_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    plan = retirement_service.get(principal.user_id, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Retirement plan not found.")
    return APIResponse.success(
        message="Retirement plan retrieved successfully",
        data=plan.model_dump(mode="json"),
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


@router.delete("/{plan_id}", summary="Delete a saved retirement plan")
def delete_retirement_plan(
    plan_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
):
    deleted = retirement_service.delete(principal.user_id, plan_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Retirement plan not found.")
    return APIResponse.success(
        message="Retirement plan deleted successfully",
        data=RetirementPlanDeleteResponse(plan_id=plan_id, deleted=True).model_dump(),
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )
