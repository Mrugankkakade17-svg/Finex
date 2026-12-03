import os
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import create_app
from app.ports.adapters.postgres_local_application import PostgresLocalApplicationStore
from app.repositories.goal_repo import GoalRepository
from app.repositories.paper_trading_repository import PostgresPaperTradingRepository
from app.repositories.portfolio_repository import PortfolioRepository
from app.repositories.watchlist_repository import WatchlistRepository
from app.routers import watchlists as watchlists_router
from app.routers.paper import get_paper_trading_service
from app.schemas.market import DataFreshness, MarketQuoteResponse
from app.services.goal_service import goal_service
from app.services.paper_trading_service import PaperTradingService
from app.services.portfolio_service import portfolio_service
from app.services.watchlist_service import WatchlistService

pytestmark = pytest.mark.postgres


class FixedPaperApiQuotes:
    async def get_quote_with_freshness(self, symbol: str) -> MarketQuoteResponse:
        return MarketQuoteResponse(
            symbol=symbol,
            price=100.0,
            currency="USD",
            change=0.0,
            change_pct=0.0,
            source="s8-api-isolation-test",
            as_of="2026-11-23T15:00:00Z",
            fetched_at="2026-11-23T15:00:00Z",
            freshness=DataFreshness.DELAYED,
            is_stale=False,
            error=None,
        )


@pytest.mark.asyncio
async def test_paper_api_isolates_jwt_users_and_postgres_ledger(postgres_db, monkeypatch) -> None:
    user_a, user_b = str(uuid4()), str(uuid4())
    async with postgres_db.begin() as connection:
        for user_id in (user_a, user_b):
            await connection.execute(
                text(
                    "INSERT INTO finex.users(user_id,email,password_hash,name) "
                    "VALUES(:user_id,:email,'test-hash','S8 paper API isolation test')"
                ),
                {"user_id": user_id, "email": f"{user_id}@s8-paper.test"},
            )

    settings = Settings(
        app_persistence="postgresql",
        app_database_url=os.environ["DATABASE_URL"],
        paper_trading_initial_cash=Decimal("1000.00"),
        paper_trading_fee_bps=10,
    )
    service = PaperTradingService(
        PostgresPaperTradingRepository(settings),
        FixedPaperApiQuotes(),
        settings,
        clock=lambda: datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc),
        market_open=lambda _exchange, _now: True,
    )
    application = create_app(settings)
    application.dependency_overrides[get_paper_trading_service] = lambda: service
    monkeypatch.setattr(
        "app.repositories.feature_flag_repository.is_flag_enabled",
        lambda _flag_key: True,
    )
    headers_a = {
        "Authorization": f"Bearer {create_access_token({'sub': user_a, 'user_id': user_a})}"
    }
    headers_b = {
        "Authorization": f"Bearer {create_access_token({'sub': user_b, 'user_id': user_b})}"
    }
    order = {
        "instrument_id": "AAPL",
        "exchange": "NASDAQ",
        "side": "BUY",
        "quantity": 2,
        "idempotency_key": f"s8-buy-{uuid4().hex}",
    }

    with TestClient(application) as client:
        buy = client.post("/api/v1/paper/orders", json=order, headers=headers_a)
        account_b_before = client.get("/api/v1/paper/account", headers=headers_b)
        sell = client.post(
            "/api/v1/paper/orders",
            json={
                **order,
                "side": "SELL",
                "quantity": 1,
                "idempotency_key": f"s8-sell-{uuid4().hex}",
            },
            headers=headers_a,
        )
        account_a = client.get("/api/v1/paper/account", headers=headers_a)
        positions_a = client.get("/api/v1/paper/positions", headers=headers_a)
        orders_a = client.get("/api/v1/paper/orders", headers=headers_a)
        account_b = client.get("/api/v1/paper/account", headers=headers_b)
        positions_b = client.get("/api/v1/paper/positions", headers=headers_b)
        orders_b = client.get("/api/v1/paper/orders", headers=headers_b)
        unauthenticated = client.get("/api/v1/paper/account")

    assert application.state.settings.app_persistence == "postgresql"
    assert buy.status_code == 201, buy.text
    assert sell.status_code == 201, sell.text
    assert account_b_before.status_code == 200
    assert account_b_before.json()["data"]["cash_balance"] == "1000.00"
    assert account_b_before.json()["data"]["positions"] == []
    assert account_a.status_code == positions_a.status_code == orders_a.status_code == 200
    assert account_a.json()["data"]["cash_balance"] == "899.70"
    assert [row["quantity"] for row in positions_a.json()["data"]] == [1]
    assert {row["side"] for row in orders_a.json()["data"]} == {"BUY", "SELL"}
    assert account_b.status_code == positions_b.status_code == orders_b.status_code == 200
    assert account_b.json()["data"]["cash_balance"] == "1000.00"
    assert account_b.json()["data"]["positions"] == []
    assert positions_b.json()["data"] == []
    assert orders_b.json()["data"] == []
    assert account_a.json()["data"]["account_id"] != account_b.json()["data"]["account_id"]
    assert unauthenticated.status_code == 401

    async with postgres_db.connect() as connection:
        ledger = await connection.execute(
            text(
                "SELECT user_id, account_id, cash_delta_cents FROM finex.paper_ledger "
                "WHERE user_id IN (:user_a, :user_b)"
            ),
            {"user_a": user_a, "user_b": user_b},
        )
        ledger_rows = ledger.mappings().all()
        orders = await connection.execute(
            text(
                "SELECT user_id, side FROM finex.paper_orders WHERE user_id IN (:user_a, :user_b)"
            ),
            {"user_a": user_a, "user_b": user_b},
        )
        order_rows = orders.mappings().all()

    ledger_a = [row for row in ledger_rows if row["user_id"] == user_a]
    ledger_b = [row for row in ledger_rows if row["user_id"] == user_b]
    assert len(ledger_a) == 3
    assert len(ledger_b) == 1
    assert {row["account_id"] for row in ledger_a} == {account_a.json()["data"]["account_id"]}
    assert {row["account_id"] for row in ledger_b} == {account_b.json()["data"]["account_id"]}
    assert sum(row["cash_delta_cents"] for row in ledger_a) == 89_970
    assert sum(row["cash_delta_cents"] for row in ledger_b) == 100_000
    assert [row["side"] for row in order_rows if row["user_id"] == user_a].count("BUY") == 1
    assert [row["side"] for row in order_rows if row["user_id"] == user_a].count("SELL") == 1
    assert [row for row in order_rows if row["user_id"] == user_b] == []


@pytest.mark.asyncio
async def test_portfolio_goal_and_watchlist_apis_isolate_jwt_users_in_postgres(
    postgres_db, monkeypatch
) -> None:
    import app.repositories.goal_repo as goal_repo_module
    import app.repositories.portfolio_repository as portfolio_repo_module
    import app.repositories.watchlist_repository as watchlist_repo_module

    settings = Settings(
        app_persistence="postgresql",
        app_database_url=os.environ["DATABASE_URL"],
    )
    monkeypatch.setattr(goal_repo_module, "get_settings", lambda: settings)
    monkeypatch.setattr(portfolio_repo_module, "get_settings", lambda: settings)
    monkeypatch.setattr(watchlist_repo_module, "get_settings", lambda: settings)
    application = create_app(settings)
    assert isinstance(application.state.local_application_store, PostgresLocalApplicationStore)
    with application.state.local_application_store.transaction():
        pass

    goals_repository = GoalRepository()
    portfolios_repository = PortfolioRepository()
    watchlists_repository = WatchlistRepository()
    assert goals_repository._use_postgres()
    assert portfolios_repository._postgres_store is not None
    assert watchlists_repository.is_postgres
    monkeypatch.setattr(goal_service, "repository", goals_repository)
    monkeypatch.setattr(portfolio_service, "repo", portfolios_repository)

    application.dependency_overrides[watchlists_router._get_service] = lambda: WatchlistService(
        watchlists_repository
    )
    user_a, user_b = str(uuid4()), str(uuid4())
    headers_a = {
        "Authorization": f"Bearer {create_access_token({'sub': user_a, 'user_id': user_a})}"
    }
    headers_b = {
        "Authorization": f"Bearer {create_access_token({'sub': user_b, 'user_id': user_b})}"
    }
    async with postgres_db.begin() as connection:
        for user_id in (user_a, user_b):
            await connection.execute(
                text(
                    "INSERT INTO finex.users(user_id,email,password_hash,name) "
                    "VALUES(:user_id,:email,'test-hash','S8 domain isolation test')"
                ),
                {"user_id": user_id, "email": f"{user_id}@s8-domains.test"},
            )

    with TestClient(application) as client:
        portfolio = client.post(
            "/api/v1/portfolios",
            headers=headers_a,
            json={"name": "S8 PostgreSQL private portfolio", "currency": "USD"},
        )
        assert portfolio.status_code == 201, portfolio.text
        portfolio_id = portfolio.json()["data"]["portfolio_id"]
        portfolios_b = client.get("/api/v1/portfolios", headers=headers_b)
        portfolio_read_b = client.get(f"/api/v1/portfolios/{portfolio_id}", headers=headers_b)

        goal = client.post(
            "/api/v1/goals",
            headers=headers_a,
            json={
                "title": f"S8 PostgreSQL private goal {uuid4().hex}",
                "target_amount": 5000,
                "current_amount": 1000,
                "horizon_years": 5,
                "monthly_contribution": 100,
                "expected_annual_return_pct": 6,
            },
        )
        assert goal.status_code == 200, goal.text
        goal_id = goal.json()["data"]["goal_id"]
        goals_b = client.get("/api/v1/goals", headers=headers_b)
        goal_read_b = client.get(f"/api/v1/goals/{goal_id}", headers=headers_b)

        watchlist = client.post(
            "/api/v1/watchlists",
            headers=headers_a,
            json={"name": f"S8 PostgreSQL private watchlist {uuid4().hex}"},
        )
        assert watchlist.status_code == 201, watchlist.text
        watchlist_id = watchlist.json()["data"]["watchlist_id"]
        item = client.post(
            f"/api/v1/watchlists/{watchlist_id}/items",
            headers=headers_a,
            json={"instrument_id": "AAPL"},
        )
        assert item.status_code == 201, item.text
        watchlists_b = client.get("/api/v1/watchlists", headers=headers_b)
        watchlist_read_b = client.get(f"/api/v1/watchlists/{watchlist_id}", headers=headers_b)

    assert portfolios_b.status_code == 200
    assert portfolios_b.json()["data"] == []
    assert portfolio_read_b.status_code == 404
    assert goals_b.status_code == 200
    assert goals_b.json()["data"] == []
    assert goal_read_b.status_code == 404
    assert watchlists_b.status_code == 200
    assert watchlists_b.json()["data"]["items"] == []
    assert watchlist_read_b.status_code == 404


@pytest.mark.asyncio
async def test_local_onboarding_api_isolates_postgres_backed_personas(postgres_db) -> None:
    settings = Settings(
        local_app_enabled=True,
        app_persistence="postgresql",
        app_database_url=os.environ["DATABASE_URL"],
    )
    application = create_app(settings)
    assert isinstance(application.state.local_application_store, PostgresLocalApplicationStore)

    with TestClient(application) as client:
        login_a = client.post("/api/v1/local-auth/mock-login", json={"alias": "learner-a"})
        login_b = client.post("/api/v1/local-auth/mock-login", json={"alias": "learner-b"})
        assert login_a.status_code == login_b.status_code == 200
        headers_a = {"Authorization": f"Bearer {login_a.json()['data']['access_token']}"}
        headers_b = {"Authorization": f"Bearer {login_b.json()['data']['access_token']}"}

        before_b = client.get("/api/v1/local-onboarding/state", headers=headers_b)
        draft = client.put(
            "/api/v1/local-onboarding/draft",
            headers=headers_a,
            json={
                "profile_schema_version": "profile.v1",
                "display_name": f"S8 isolation {uuid4().hex}",
                "experience_level": "beginner",
            },
        )
        consent = client.post(
            "/api/v1/local-onboarding/consent",
            headers=headers_a,
            json={"consent_version": "consent.v1", "consent_given": True},
        )
        after_a = client.get("/api/v1/local-onboarding/state", headers=headers_a)
        after_b = client.get("/api/v1/local-onboarding/state", headers=headers_b)

    assert before_b.status_code == draft.status_code == consent.status_code == 200
    assert after_a.status_code == after_b.status_code == 200
    assert after_a.json()["data"]["draft"]["display_name"].startswith("S8 isolation ")
    assert after_a.json()["data"]["consent"]["accepted"] is True
    assert after_b.json()["data"] == before_b.json()["data"]
