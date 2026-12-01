from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from app.auth.principal import Principal, get_current_principal
from app.main import create_app
from app.routers.twin import get_twin_service
from app.services.twin_service import TwinService


class OwnedPortfolioSource:
    async def list_portfolios(self, user_id: str):
        if user_id != "twin-user-a":
            return []
        return [SimpleNamespace(currency="USD", total_value=Decimal("2500.00"))]


class OwnedPaperSource:
    def get_account(self, user_id: str):
        if user_id != "twin-user-a":
            return {
                "cash_balance": Decimal("0.00"),
                "total_equity": Decimal("0.00"),
                "currency": "USD",
            }
        return {
            "cash_balance": Decimal("1000.00"),
            "total_equity": Decimal("1200.00"),
            "currency": "USD",
        }


class OwnedSpendingSource:
    def list_transactions(self, user_id: str):
        if user_id != "twin-user-a":
            return []
        return [SimpleNamespace(date="2026-11-28", amount=Decimal("100.00"))]


def _test_principal(request: Request) -> Principal:
    user_id = request.headers.get("X-Test-User")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authorization header missing")
    return Principal(user_id=user_id)


def _test_twin_service() -> TwinService:
    return TwinService(
        portfolio_source=OwnedPortfolioSource(),
        paper_source=OwnedPaperSource(),
        spending_source=OwnedSpendingSource(),
    )


def test_twin_route_requires_authentication():
    application = create_app()
    application.dependency_overrides[get_twin_service] = _test_twin_service

    with TestClient(application) as client:
        response = client.get("/api/v1/twin")

    assert response.status_code == 401


def test_twin_route_returns_authenticated_user_snapshot_contract():
    application = create_app()
    application.dependency_overrides[get_current_principal] = _test_principal
    application.dependency_overrides[get_twin_service] = _test_twin_service

    with TestClient(application) as client:
        response = client.get(
            "/api/v1/twin?as_of_date=2026-11-28",
            headers={"X-Test-User": "twin-user-a"},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["data"]["as_of_date"] == "2026-11-28"
    assert body["data"]["figures"] == [
        {
            "label": "manual investment assets",
            "source": "manual_portfolios",
            "currency": "USD",
            "amount": "2500.00",
            "kind": "assets",
        },
        {
            "label": "paper account equity (cash plus paper positions)",
            "source": "paper_account",
            "currency": "USD",
            "amount": "1200.00",
            "kind": "simulated_assets",
        },
    ]
    assert body["data"]["combined_net_worth"] is None
    assert body["data"]["liabilities"]["complete"] is False
    assert body["meta"]["dataStatus"] == "CACHED"


def test_twin_route_does_not_return_another_users_figures():
    application = create_app()
    application.dependency_overrides[get_current_principal] = lambda: Principal(
        user_id="different-user"
    )
    application.dependency_overrides[get_twin_service] = _test_twin_service

    with TestClient(application) as client:
        response = client.get("/api/v1/twin")

    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert body["figures"] == [
        {
            "label": "paper account equity (cash plus paper positions)",
            "source": "paper_account",
            "currency": "USD",
            "amount": "0.00",
            "kind": "simulated_assets",
        }
    ]


def test_what_if_route_requires_authentication():
    application = create_app()
    application.dependency_overrides[get_twin_service] = _test_twin_service

    with TestClient(application) as client:
        response = client.post("/api/v1/twin/what-if", json={})

    assert response.status_code == 401


def test_what_if_route_returns_simulated_seeded_response():
    application = create_app()
    application.dependency_overrides[get_current_principal] = _test_principal
    application.dependency_overrides[get_twin_service] = _test_twin_service
    payload = {
        "initial_value": 1000.0,
        "annualized_return": 0.0,
        "annualized_volatility": 0.0,
        "horizon_months": 12,
        "num_paths": 8,
        "seed": 42,
        "currency": "USD",
        "events": [{"label": "Moving costs", "month": 6, "amount": -100.0}],
    }

    with TestClient(application) as client:
        first = client.post(
            "/api/v1/twin/what-if", json=payload, headers={"X-Test-User": "twin-user-a"}
        )
        second = client.post(
            "/api/v1/twin/what-if", json=payload, headers={"X-Test-User": "twin-user-b"}
        )

    assert first.status_code == 200, first.text
    assert first.json()["data"] == second.json()["data"]
    assert first.json()["data"]["status"] == "SIMULATED"
    assert first.json()["meta"]["dataStatus"] == "SIMULATED"
    assert first.json()["data"]["baseline"]["mean_final_value"] == 1000.0
    assert first.json()["data"]["scenario"]["mean_final_value"] == 900.0


def test_what_if_route_rejects_event_after_horizon():
    application = create_app()
    application.dependency_overrides[get_current_principal] = _test_principal
    application.dependency_overrides[get_twin_service] = _test_twin_service
    payload = {
        "initial_value": 1000.0,
        "annualized_return": 0.02,
        "annualized_volatility": 0.1,
        "horizon_months": 6,
        "num_paths": 8,
        "seed": 42,
        "currency": "USD",
        "events": [{"label": "Tuition", "month": 8, "amount": -50.0}],
    }

    with TestClient(application) as client:
        response = client.post(
            "/api/v1/twin/what-if", json=payload, headers={"X-Test-User": "twin-user-a"}
        )

    assert response.status_code == 422
