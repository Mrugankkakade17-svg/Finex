"""Authenticated saved-simulation API and owner-isolation tests."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import create_app
from app.repositories.simulation_repository import SimulationRepository
from app.routers import simulations as simulations_router
from app.services.simulation_service import SimulationService


def _headers(user_id: str) -> dict[str, str]:
    token = create_access_token({"sub": user_id, "user_id": user_id})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def simulation_client(tmp_path: Path):
    db_path = tmp_path / "simulations.sqlite3"
    settings = Settings(app_persistence="sqlite", local_db_path=db_path)
    repository = SimulationRepository(db_path=db_path, settings=settings)
    service = SimulationService(repository)
    application = create_app(settings)
    application.dependency_overrides[simulations_router.get_simulation_service] = lambda: service
    with TestClient(application) as client:
        yield client, db_path


def _config(**overrides):
    config = {
        "initial_value": 1000,
        "annualized_return": 0.05,
        "annualized_volatility": 0.1,
        "time_horizon_years": 1,
        "num_paths": 16,
        "steps_per_year": 12,
        "seed": 7,
    }
    config.update(overrides)
    return config


def test_simulation_routes_require_authentication(simulation_client) -> None:
    client, _ = simulation_client
    assert client.post("/api/v1/simulations", json=_config()).status_code == 401
    assert client.get("/api/v1/simulations").status_code == 401
    assert client.get("/api/v1/simulations/run-1").status_code == 401
    assert client.delete("/api/v1/simulations/run-1").status_code == 401


def test_simulation_openapi_contract_documents_request_and_saved_run_responses(
    simulation_client,
) -> None:
    client, _ = simulation_client
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]["/api/v1/simulations"]
    assert paths["post"]["requestBody"]["required"] is True
    assert "201" in paths["post"]["responses"]
    assert "200" in paths["get"]["responses"]
    assert "/api/v1/simulations/{run_id}" in schema["paths"]


def test_create_list_get_and_delete_saved_runs_are_user_scoped(simulation_client) -> None:
    client, db_path = simulation_client
    owner = _headers("s4-pa01-owner")
    other = _headers("s4-pa01-other")

    first = client.post("/api/v1/simulations", headers=owner, json=_config())
    assert first.status_code == 201
    first_data = first.json()["data"]
    run_id = first_data["run_id"]
    assert first_data["actual_seed"] == 7
    assert first_data["result"]["final_values"]

    replay = client.post("/api/v1/simulations", headers=owner, json=_config())
    assert replay.status_code == 201
    assert replay.json()["data"]["result"] == first_data["result"]

    owner_runs = client.get("/api/v1/simulations", headers=owner)
    assert owner_runs.status_code == 200
    assert len(owner_runs.json()["data"]) == 2
    assert all("result" not in item for item in owner_runs.json()["data"])

    other_runs = client.get("/api/v1/simulations", headers=other)
    assert other_runs.status_code == 200
    assert other_runs.json()["data"] == []
    assert client.get(f"/api/v1/simulations/{run_id}", headers=other).status_code == 404
    assert client.delete(f"/api/v1/simulations/{run_id}", headers=other).status_code == 404

    detail = client.get(f"/api/v1/simulations/{run_id}", headers=owner)
    assert detail.status_code == 200
    assert detail.json()["data"]["result"] == first_data["result"]

    reloaded = SimulationRepository(
        db_path=db_path,
        settings=Settings(app_persistence="sqlite", local_db_path=db_path),
    )
    assert reloaded.get_for_user("s4-pa01-owner", run_id) is not None
    assert reloaded.get_for_user("s4-pa01-other", run_id) is None

    deleted = client.delete(f"/api/v1/simulations/{run_id}", headers=owner)
    assert deleted.status_code == 200
    assert deleted.json()["data"] == {"run_id": run_id, "deleted": True}
    assert client.get(f"/api/v1/simulations/{run_id}", headers=owner).status_code == 404


@pytest.mark.parametrize(
    "overrides",
    [
        {"annualized_volatility": -0.1},
        {"num_paths": 50_000, "time_horizon_years": 100, "steps_per_year": 1000},
    ],
)
def test_invalid_or_oversized_requests_are_rejected_without_saving(
    simulation_client, overrides
) -> None:
    client, _ = simulation_client
    owner = _headers("s4-pa01-invalid")
    response = client.post("/api/v1/simulations", headers=owner, json=_config(**overrides))
    assert response.status_code == 422
    assert client.get("/api/v1/simulations", headers=owner).json()["data"] == []
