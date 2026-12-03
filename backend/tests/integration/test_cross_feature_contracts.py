"""Market, portfolio, goal, and alert contracts exercised in one journey.

When DATABASE_URL or APP_DATABASE_URL points at PostgreSQL, this journey uses
the migrated PostgreSQL repositories. Local runs use isolated SQLite storage.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.adapters.market_data_adapter import MockMarketDataProvider
from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import create_app
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.repositories.alert_repository import AlertRepository
from app.repositories.goal_repo import GoalRepository
from app.repositories.portfolio_repository import PortfolioRepository
from app.schemas.market import DataFreshness, MarketQuoteResponse
from app.services.goal_service import GoalService
from app.services.portfolio_service import PortfolioService


class _DeterministicMarketService:
    async def get_quote_with_freshness(self, symbol: str):
        now = datetime.now(timezone.utc).isoformat()
        return MarketQuoteResponse(
            symbol=symbol.upper(),
            price=188.5,
            currency="USD",
            change=1.25,
            change_pct=0.67,
            source="contract-fixture",
            as_of=now,
            fetched_at=now,
            freshness=DataFreshness.CACHED,
        )


def _headers(user_id: str) -> dict[str, str]:
    token = create_access_token({"sub": user_id, "user_id": user_id})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def cross_feature_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[TestClient, str, str, bool, Path, AlertRepository]:
    database_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
    postgres = bool(database_url)
    owner_a, owner_b = f"li01-{uuid4()}", f"li01-{uuid4()}"
    sqlite_path = tmp_path / "s7-li01.sqlite3"
    settings = Settings(
        app_persistence="postgresql" if postgres else "sqlite",
        app_database_url=database_url or "",
        local_db_path=sqlite_path,
    )

    if postgres:
        import psycopg

        dsn = postgres_dsn(database_url or "")
        with psycopg.connect(dsn) as connection:
            for user_id in (owner_a, owner_b):
                connection.execute(
                    """INSERT INTO finex.users (user_id, email, password_hash, name)
                       VALUES (%s, %s, 'contract-test', 'S7-LI01 Contract')""",
                    (user_id, f"{user_id}@test.finex"),
                )

    import app.jobs.evaluate_alerts as evaluate_alerts
    import app.repositories.portfolio_repository as portfolio_repository_module
    import app.routers.alerts as alerts_router
    import app.routers.goals as goals_router
    import app.routers.portfolio as portfolio_router
    import app.services.goal_service as goal_service_module
    import app.services.market_service as market_service_module
    import app.services.portfolio_service as portfolio_service_module

    monkeypatch.setattr(portfolio_repository_module, "get_settings", lambda: settings)
    portfolio_repository = PortfolioRepository()
    portfolio_service = PortfolioService(
        portfolio_repository,
        MockMarketDataProvider({"AAPL": {"price": 188.5, "change": 1.25, "change_pct": 0.67}}),
    )
    goal_repository = GoalRepository(sqlite_path)
    goal_repository.settings = settings
    goal_service = GoalService(goal_repository)
    alert_repository = AlertRepository(sqlite_path)
    alert_repository.settings = settings

    monkeypatch.setattr(portfolio_router, "portfolio_service", portfolio_service)
    monkeypatch.setattr(portfolio_service_module, "portfolio_service", portfolio_service)
    monkeypatch.setattr(goals_router, "goal_service", goal_service)
    monkeypatch.setattr(goal_service_module, "goal_service", goal_service)
    monkeypatch.setattr(alerts_router, "alert_repository", alert_repository)
    monkeypatch.setattr(evaluate_alerts, "alert_repository", alert_repository)
    monkeypatch.setattr(evaluate_alerts, "get_settings", lambda: settings)
    monkeypatch.setattr(market_service_module, "market_service", _DeterministicMarketService())

    application = create_app(settings)
    try:
        with TestClient(application) as client:
            yield client, owner_a, owner_b, postgres, sqlite_path, alert_repository
    finally:
        if postgres:
            import psycopg

            with psycopg.connect(postgres_dsn(database_url or "")) as connection:
                connection.execute(
                    "DELETE FROM finex.users WHERE user_id IN (%s, %s)",
                    (owner_a, owner_b),
                )
                connection.execute(
                    "DELETE FROM finex.local_users WHERE user_id IN (%s, %s)",
                    (owner_a, owner_b),
                )


def test_market_portfolio_goal_alert_contracts_and_user_isolation(
    cross_feature_client: tuple[TestClient, str, str, bool, Path, AlertRepository],
) -> None:
    client, owner_a, owner_b, postgres, sqlite_path, alert_repository = cross_feature_client
    user_a, user_b = _headers(owner_a), _headers(owner_b)

    # Market catalogue contract feeds the symbol used in a persisted portfolio holding.
    market = client.get("/api/v1/market/instruments", params={"query": "AAPL"})
    assert market.status_code == 200
    market_data = market.json()["data"]
    assert market_data["count"] >= 1
    assert {"symbol", "name", "exchange", "currency"} <= set(market_data["items"][0])
    assert market_data["items"][0]["symbol"] == "AAPL"

    portfolio = client.post(
        "/api/v1/portfolios",
        headers=user_a,
        json={"name": "LI01 Growth", "currency": "USD"},
    )
    assert portfolio.status_code == 201
    portfolio_data = portfolio.json()["data"]
    portfolio_id = portfolio_data["portfolio_id"]
    holding = client.post(
        f"/api/v1/portfolios/{portfolio_id}/holdings",
        headers=user_a,
        json={"symbol": "AAPL", "quantity": 2, "avg_buy_price": 150},
    )
    assert holding.status_code == 201
    assert holding.json()["data"]["current_price"] == 188.5
    summary = client.get(f"/api/v1/portfolios/{portfolio_id}/summary", headers=user_a)
    assert summary.status_code == 200
    assert summary.json()["data"]["holdings_count"] == 1
    assert summary.json()["data"]["total_value"] == 377.0
    assert client.get(f"/api/v1/portfolios/{portfolio_id}", headers=user_b).status_code == 404

    goal = client.post(
        "/api/v1/goals",
        headers=user_a,
        json={
            "title": "Emergency reserve",
            "target_amount": 10000,
            "current_amount": 0,
            "horizon_years": 1,
            "monthly_contribution": 1,
            "expected_annual_return_pct": 0,
        },
    )
    assert goal.status_code == 200
    goal_id = goal.json()["data"]["goal_id"]
    assert client.get(f"/api/v1/goals/{goal_id}", headers=user_a).status_code == 200
    assert client.get(f"/api/v1/goals/{goal_id}", headers=user_b).status_code == 404

    created_rules = []
    for body in (
        {
            "rule_name": "AAPL price",
            "condition_type": "PRICE_THRESHOLD",
            "target_symbol_or_goal": "AAPL",
            "comparison_operator": "GT",
            "threshold_value": 180,
        },
        {
            "rule_name": "Portfolio drift",
            "condition_type": "CONCENTRATION_LIMIT",
            "target_symbol_or_goal": portfolio_id,
            "comparison_operator": "GTE",
            "threshold_value": 0,
        },
        {
            "rule_name": "Goal progress",
            "condition_type": "GOAL_OFF_TRACK",
            "target_symbol_or_goal": goal_id,
            "comparison_operator": "LT",
            "threshold_value": 50,
        },
    ):
        created = client.post("/api/v1/alerts/rules", headers=user_a, json=body)
        assert created.status_code == 200
        created_rules.append(created.json()["data"]["rule_id"])

    assert client.get("/api/v1/alerts/rules", headers=user_b).json()["data"]
    assert not {
        rule["rule_id"]
        for rule in client.get("/api/v1/alerts/rules", headers=user_b).json()["data"]
    } & set(created_rules)

    from app.jobs.evaluate_alerts import DatabaseAlertEventWriter, run_alert_evaluation

    result = run_alert_evaluation(
        user_ids=[owner_a],
        event_writer=DatabaseAlertEventWriter(),
        rules_provider=lambda user_id: alert_repository.list_rules(user_id, seed_if_empty=False),
    )
    assert result["rules_seen"] == 3
    assert result["rules_failed"] == 0
    assert result["events_created"] >= 2

    # Replay is idempotent; the same user's evaluator events are not duplicated.
    replay = run_alert_evaluation(
        user_ids=[owner_a],
        event_writer=DatabaseAlertEventWriter(),
        rules_provider=lambda user_id: alert_repository.list_rules(user_id, seed_if_empty=False),
    )
    assert replay["events_created"] == 0

    if postgres:
        import psycopg

        with psycopg.connect(
            postgres_dsn(os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL") or "")
        ) as connection:
            event_owners = connection.execute(
                "SELECT DISTINCT user_id FROM finex.alert_events WHERE user_id = %s",
                (owner_a,),
            ).fetchall()
        assert event_owners == [(owner_a,)]
    else:
        with sqlite3.connect(sqlite_path) as connection:
            event_owners = connection.execute(
                "SELECT DISTINCT user_id FROM alert_events WHERE user_id = ?", (owner_a,)
            ).fetchall()
        assert event_owners == [(owner_a,)]
