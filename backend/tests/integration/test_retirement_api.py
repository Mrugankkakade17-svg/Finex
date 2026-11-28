from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.principal import Principal, get_current_principal
from app.repositories.retirement_repository import RetirementRepository
from app.routers.retirement import router
from app.services.retirement_service import retirement_service

PAYLOAD = {
    "title": "Retirement scenario",
    "current_age": 35,
    "retirement_age": 65,
    "life_expectancy": 90,
    "current_corpus": "100000",
    "monthly_contribution": "1000",
    "monthly_expenses": "3000",
    "expected_annual_return_pct": "6",
    "inflation_pct": "3",
    "withdrawal_rate_pct": "4",
}


def test_retirement_routes_persist_isolate_and_preserve_envelope(tmp_path):
    previous_repository = retirement_service.repository
    retirement_service.repository = RetirementRepository(tmp_path / "api.sqlite3")
    user = {"id": "user-a"}
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_principal] = lambda: Principal(user_id=user["id"])
    client = TestClient(app)
    try:
        created = client.post("/api/v1/retirement/plans", json=PAYLOAD)
        assert created.status_code == 201
        body = created.json()
        assert body["data"]["title"] == PAYLOAD["title"]
        assert body["meta"]["apiVersion"] == "v1"
        plan_id = body["data"]["plan_id"]

        assert client.get("/api/v1/retirement/plans").json()["data"][0]["plan_id"] == plan_id
        assert client.get(f"/api/v1/retirement/plans/{plan_id}").status_code == 200

        user["id"] = "user-b"
        assert client.get("/api/v1/retirement/plans").json()["data"] == []
        assert client.get(f"/api/v1/retirement/plans/{plan_id}").status_code == 404
        assert client.delete(f"/api/v1/retirement/plans/{plan_id}").status_code == 404

        user["id"] = "user-a"
        deleted = client.delete(f"/api/v1/retirement/plans/{plan_id}")
        assert deleted.json()["data"]["deleted"] is True
    finally:
        client.close()
        app.dependency_overrides.clear()
        retirement_service.repository = previous_repository


def test_retirement_routes_require_authentication():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/v1/retirement/plans").status_code == 401
