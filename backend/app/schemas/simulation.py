"""API response models for saved simulation runs."""

from typing import Any

from ai.simulation.monte_carlo import CompoundingConvention
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt

SimulationNumber = StrictInt | StrictFloat


class SimulationRunRequest(BaseModel):
    """Strict HTTP input model; engine-level bounds are checked by MonteCarloConfig."""

    model_config = ConfigDict(extra="forbid")

    initial_value: SimulationNumber = Field(description="Positive starting portfolio value.")
    annualized_return: SimulationNumber = Field(
        description="Annualized expected return as a fraction."
    )
    annualized_volatility: SimulationNumber = Field(
        description="Annualized volatility as a fraction."
    )
    time_horizon_years: SimulationNumber = Field(description="Simulation horizon in years.")
    num_paths: StrictInt = Field(default=1000, description="Number of simulation paths.")
    steps_per_year: StrictInt = Field(default=252, description="Simulation steps per year.")
    seed: StrictInt | None = Field(default=None, description="Optional deterministic random seed.")
    periodic_contribution: SimulationNumber = Field(
        default=0.0,
        description="Cash added (+) or withdrawn (-) once per simulation step.",
    )
    compounding: CompoundingConvention = Field(default=CompoundingConvention.CONTINUOUS)


class SimulationRunSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    created_at: str
    actual_seed: int
    config: dict[str, Any]
    summary: dict[str, Any]


class SimulationRunDetail(SimulationRunSummary):
    result: dict[str, Any]


class SimulationRunDeleted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    deleted: bool
