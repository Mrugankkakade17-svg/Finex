"""Authenticated API routes for running and saving Monte Carlo simulations."""

from uuid import uuid4

from ai.simulation.monte_carlo import (
    InvalidSimulationInputError,
    MonteCarloConfig,
    NumericalInstabilityError,
)
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import ValidationError

from app.auth.principal import Principal, get_current_principal
from app.core.responses import APIResponse
from app.repositories.simulation_repository import (
    SimulationRepository,
    SimulationRepositoryError,
)
from app.schemas.envelope import SuccessEnvelope
from app.schemas.simulation import (
    SimulationRunDeleted,
    SimulationRunDetail,
    SimulationRunRequest,
    SimulationRunSummary,
)
from app.services.simulation_service import SimulationService

router = APIRouter(
    prefix="/api/v1/simulations",
    tags=["Sprint 4 - Simulations"],
    dependencies=[Depends(get_current_principal)],
)


def get_simulation_service() -> SimulationService:
    return SimulationService(SimulationRepository())


@router.post(
    "",
    response_model=SuccessEnvelope[SimulationRunDetail],
    status_code=status.HTTP_201_CREATED,
    summary="Run a seeded simulation and save its result",
)
def create_simulation(
    payload: SimulationRunRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    service: SimulationService = Depends(get_simulation_service),
):
    """Validate, run, and save a simulation for the authenticated principal."""
    try:
        config = MonteCarloConfig.model_validate(payload.model_dump(mode="python"))
        run = service.create_run(principal.user_id, config)
    except (InvalidSimulationInputError, ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except NumericalInstabilityError as exc:
        raise HTTPException(
            status_code=422,
            detail="Simulation parameters were numerically unstable.",
        ) from exc
    except SimulationRepositoryError as exc:
        raise HTTPException(status_code=503, detail="Simulation storage is unavailable.") from exc

    return APIResponse.success(
        message="Simulation completed and saved",
        data=run.model_dump(mode="json"),
        status_code=status.HTTP_201_CREATED,
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


@router.get(
    "",
    response_model=SuccessEnvelope[list[SimulationRunSummary]],
    summary="List saved simulations owned by the authenticated principal",
)
def list_simulations(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(get_current_principal),
    service: SimulationService = Depends(get_simulation_service),
):
    try:
        runs = service.list_runs(principal.user_id, limit=limit)
    except SimulationRepositoryError as exc:
        raise HTTPException(status_code=503, detail="Simulation storage is unavailable.") from exc
    return APIResponse.success(
        message="Saved simulations retrieved",
        data=[run.model_dump(mode="json") for run in runs],
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


@router.get(
    "/{run_id}",
    response_model=SuccessEnvelope[SimulationRunDetail],
    summary="Retrieve one saved simulation owned by the principal",
)
def get_simulation(
    run_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    service: SimulationService = Depends(get_simulation_service),
):
    try:
        run = service.get_run(principal.user_id, run_id)
    except SimulationRepositoryError as exc:
        raise HTTPException(status_code=503, detail="Simulation storage is unavailable.") from exc
    if run is None:
        raise HTTPException(status_code=404, detail="Simulation run not found.")
    return APIResponse.success(
        message="Saved simulation retrieved",
        data=run.model_dump(mode="json"),
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


@router.delete(
    "/{run_id}",
    response_model=SuccessEnvelope[SimulationRunDeleted],
    summary="Delete one saved simulation owned by the principal",
)
def delete_simulation(
    run_id: str,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    service: SimulationService = Depends(get_simulation_service),
):
    try:
        deleted = service.delete_run(principal.user_id, run_id)
    except SimulationRepositoryError as exc:
        raise HTTPException(status_code=503, detail="Simulation storage is unavailable.") from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Simulation run not found.")
    data = SimulationRunDeleted(run_id=run_id, deleted=True)
    return APIResponse.success(
        message="Saved simulation deleted",
        data=data.model_dump(mode="json"),
        correlation_id=getattr(request.state, "correlation_id", str(uuid4())),
        data_status="CACHED",
    )


__all__ = ["router", "get_simulation_service"]
