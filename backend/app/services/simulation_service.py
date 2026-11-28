"""Orchestrate seeded simulations and persist user-owned results."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ai.simulation.monte_carlo import MonteCarloConfig, run_monte_carlo

from app.repositories.simulation_repository import SimulationRepository
from app.schemas.simulation import SimulationRunDetail, SimulationRunSummary


class SimulationService:
    """Run simulations and keep their saved results isolated by principal."""

    def __init__(self, repository: SimulationRepository) -> None:
        self.repository = repository

    @staticmethod
    def _summary(record: dict[str, Any]) -> SimulationRunSummary:
        result = record["result"]
        summary_keys = (
            "mean_final_value",
            "median_final_value",
            "std_final_value",
            "min_final_value",
            "max_final_value",
            "theoretical_expected_value",
            "theoretical_variance",
            "percentiles",
            "probability_of_loss",
            "expected_shortfall_p05",
            "max_drawdown_stats",
        )
        return SimulationRunSummary(
            run_id=record["run_id"],
            created_at=record["created_at"],
            actual_seed=int(result["actual_seed"]),
            config=record["config"],
            summary={key: result[key] for key in summary_keys},
        )

    @staticmethod
    def _detail(record: dict[str, Any]) -> SimulationRunDetail:
        summary = SimulationService._summary(record)
        return SimulationRunDetail(**summary.model_dump(), result=record["result"])

    def create_run(self, user_id: str, config: MonteCarloConfig) -> SimulationRunDetail:
        if not user_id or not user_id.strip():
            raise ValueError("An authenticated user is required to save a simulation.")
        result = run_monte_carlo(config)
        result_data = result.model_dump(mode="json")
        run_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        config_data = config.model_dump(mode="json")
        self.repository.create(
            user_id=user_id,
            run_id=run_id,
            created_at=created_at,
            config=config_data,
            result=result_data,
        )
        return self._detail(
            {
                "run_id": run_id,
                "created_at": created_at,
                "config": config_data,
                "result": result_data,
            }
        )

    def list_runs(self, user_id: str, *, limit: int = 20) -> list[SimulationRunSummary]:
        records = self.repository.list_for_user(user_id, limit=limit)
        return [self._summary(record) for record in records]

    def get_run(self, user_id: str, run_id: str) -> SimulationRunDetail | None:
        record = self.repository.get_for_user(user_id, run_id)
        return self._detail(record) if record is not None else None

    def delete_run(self, user_id: str, run_id: str) -> bool:
        return self.repository.delete_for_user(user_id, run_id)


__all__ = ["SimulationService"]
