"""S8-LI01: Authorisation matrix — every route against anonymous, user A, user B, admin.

Sprint 8 security gate.

This module exhaustively probes every registered route in the FinEx backend
against four actors:

  * anonymous  — no Authorization header at all
  * user_a     — authenticated ordinary user (owns data seeded under user_a_id)
  * user_b     — authenticated ordinary user (owns no data, cross-user probe)
  * admin      — authenticated user with the "admin" role in their JWT payload

Acceptance criterion (from Issue #104):
  pytest tests/security -q   →   all pass

Coverage invariants checked:
  1. Public routes   → callable by all four actors, with route-specific outcomes
  2. Auth-required   → anonymous gets 401 or 403
  3. User isolation  → user_b cannot read or mutate user_a data
  4. Admin-only      → anonymous gets 401, regular users get 403, admin succeeds
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.fixtures.s2_dat_01 import S2Dat01FixtureProvider
from app.main import app, create_app
from app.repositories.spending_repository import spending_repository
from app.repositories.user_repository import user_repository
from app.repositories.watchlist_repository import WatchlistRepository
from app.routers import market as market_router
from app.routers import news as news_router
from app.routers import users as users_router
from app.routers import watchlists as watchlists_router
from app.routers.paper import get_paper_trading_service
from app.routers.twin import get_twin_service
from app.services import profile_service
from app.services.paper_trading_service import PaperTradingService
from app.services.portfolio_service import portfolio_service
from app.services.twin_service import TwinService
from app.services.watchlist_service import WatchlistService
from tests.support.paper_trading import FixedPaperQuotes, MemoryPaperTradingRepository

# ---------------------------------------------------------------------------
# Test client
# ---------------------------------------------------------------------------

client = TestClient(app, raise_server_exceptions=False)

# ---------------------------------------------------------------------------
# Token factory helpers
# ---------------------------------------------------------------------------

USER_A_ID = 1
USER_B_ID = 2
ADMIN_ID = 3


def _make_token(user_id: int | str, roles: list[str] | None = None) -> str:
    """Mint a valid, non-expired JWT for the given user_id and roles."""
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "user_id": user_id,
        "roles": roles or ["user"],
    }
    return create_access_token(payload, expires_delta=timedelta(hours=1))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_users() -> None:
    user_a = user_repository.create_user(
        "Matrix User A", "matrix-a@example.com", "not-a-real-password"
    )
    user_b = user_repository.create_user(
        "Matrix User B", "matrix-b@example.com", "not-a-real-password"
    )
    admin = user_repository.create_user(
        "Matrix Admin", "matrix-admin@example.com", "not-a-real-password"
    )
    assert user_a.id == USER_A_ID
    assert user_b.id == USER_B_ID
    assert admin.id == ADMIN_ID


class MatrixFraudRepository:
    def __init__(self) -> None:
        self.checks: dict[tuple[str, str], Any] = {}
        self.feedback: dict[tuple[str, str], dict[str, Any]] = {}

    def save_check(self, user_id: str, analysis: Any) -> None:
        self.checks[(user_id, analysis.analysis_id)] = analysis

    def submit_feedback(
        self,
        *,
        user_id: str,
        check_id: str,
        feedback_id: str,
        feedback_label: str,
        notes: str | None,
    ) -> dict[str, Any] | None:
        if (user_id, check_id) not in self.checks:
            return None
        feedback = {
            "feedback_id": feedback_id,
            "analysis_id": check_id,
            "user_id": user_id,
            "feedback_category": feedback_label,
            "user_comments": notes,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "SUBMITTED",
        }
        self.feedback[(user_id, feedback_id)] = feedback
        return feedback

    def get_feedback(self, *, user_id: str, feedback_id: str) -> dict[str, Any] | None:
        return self.feedback.get((user_id, feedback_id))

    def list_feedback(self, *, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return [row for (owner, _), row in self.feedback.items() if owner == user_id][:limit]


@pytest.fixture(scope="module")
def token_a() -> str:
    return _make_token(USER_A_ID)


@pytest.fixture(scope="module")
def token_b() -> str:
    return _make_token(USER_B_ID)


@pytest.fixture(scope="module")
def token_admin() -> str:
    return _make_token(ADMIN_ID, roles=["user", "admin"])


@pytest.fixture
def memory_user_repositories(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(users_router, "user_repository", user_repository)
    monkeypatch.setattr(profile_service, "user_repository", user_repository)


# ---------------------------------------------------------------------------
# 1. PUBLIC ROUTES — no auth required
# ---------------------------------------------------------------------------
# Every actor (including anonymous) MUST receive a non-401/403 response.

PUBLIC_ROUTES: list[tuple[str, str]] = [
    ("GET", "/"),
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
]


@pytest.mark.parametrize("method,path", PUBLIC_ROUTES, ids=[f"{m} {p}" for m, p in PUBLIC_ROUTES])
def test_public_routes_allow_anonymous(method: str, path: str) -> None:
    """Public endpoints must respond without any Authorization header."""
    resp = client.request(method, path)
    assert resp.status_code not in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_403_FORBIDDEN,
    ), (
        f"Public route {method} {path} unexpectedly requires authentication "
        f"(HTTP {resp.status_code})"
    )


@pytest.mark.parametrize("method,path", PUBLIC_ROUTES, ids=[f"{m} {p}" for m, p in PUBLIC_ROUTES])
def test_public_routes_allow_authenticated(method: str, path: str, token_a: str) -> None:
    """Public endpoints must also respond correctly when a valid token is supplied."""
    resp = client.request(method, path, headers=_auth(token_a))
    assert resp.status_code not in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_403_FORBIDDEN,
    ), f"Public route {method} {path} rejected authenticated user (HTTP {resp.status_code})"


# ---------------------------------------------------------------------------
# 2. AUTH-REQUIRED ROUTES — anonymous must be rejected
# ---------------------------------------------------------------------------
# Shape: (router_tag, method, path, json_body | None)

AUTH_REQUIRED_ROUTES: list[tuple[str, str, str, dict[str, Any] | None]] = [
    # --- Auth router (protected endpoints) ---
    ("auth", "GET", "/api/v1/auth/me", None),
    ("auth", "POST", "/api/v1/auth/logout", None),
    # --- Users ---
    ("users", "GET", "/api/v1/users/me", None),
    ("users", "GET", "/api/v1/users", None),
    # --- Profile ---
    ("profile", "GET", "/api/v1/users/me/profile", None),
    ("profile", "PUT", "/api/v1/users/me/profile", {"display_name": "Test"}),
    # --- Risk ---
    ("risk", "GET", "/api/v1/risk/questions", None),
    (
        "risk",
        "POST",
        "/api/v1/risk/assessments",
        {
            "questionnaire_version": "v1",
            "answers": [
                {"question_id": "q1", "answer": "A"},
                {"question_id": "q2", "answer": "B"},
            ],
        },
    ),
    # --- Goals ---
    ("goals", "GET", "/api/v1/goals", None),
    (
        "goals",
        "POST",
        "/api/v1/goals",
        {
            "title": "Emergency Fund",
            "target_amount": 50000.0,
            "current_amount": 5000.0,
            "horizon_years": 5,
            "monthly_contribution": 500.0,
            "expected_annual_return_pct": 7.0,
        },
    ),
    ("goals", "GET", f"/api/v1/goals/{uuid.uuid4()}", None),
    # --- Spending ---
    ("spending", "GET", "/api/v1/spending/transactions", None),
    ("spending", "GET", "/api/v1/spending/trends", None),
    # --- Alerts ---
    ("alerts", "GET", "/api/v1/alerts/rules", None),
    ("alerts", "GET", "/api/v1/alerts/notifications", None),
    ("alerts", "GET", "/api/v1/alerts/events", None),
    ("alerts", "GET", "/api/v1/alerts/preferences", None),
    ("alerts", "PATCH", "/api/v1/alerts/preferences", {}),
    ("alerts", "PATCH", "/api/v1/alerts/rules/" + "{rule_id}", {}),
    # --- Privacy ---
    ("privacy", "GET", "/api/v1/privacy/consent", None),
    (
        "privacy",
        "POST",
        "/api/v1/privacy/action",
        {"action": "EXPORT", "confirm_explicit": True},
    ),
    # --- AI Assistant ---
    ("ai_assistant", "POST", "/api/v1/ai/chat", {"message": "What is diversification?"}),
    (
        "ai_assistant",
        "POST",
        "/api/v1/ai/feedback",
        {"message_id": "msg-001", "rating": "THUMBS_UP"},
    ),  # noqa: E501
    # --- Ops Hardening ---
    ("ops", "GET", "/api/v1/ops/observability", None),
    ("ops", "GET", "/api/v1/ops/flags", None),
    ("ops", "GET", "/api/v1/ops/preflight", None),
    # --- Release / Handover ---
    ("release", "GET", "/api/v1/release/manifest", None),
    ("release", "GET", "/api/v1/release/uat-signoffs", None),
    ("release", "GET", "/api/v1/release/dr-drill", None),
    ("release", "GET", "/api/v1/release/handover", None),
    # --- Watchlists ---
    ("watchlists", "GET", "/api/v1/watchlists", None),
    # --- Portfolio ---
    ("portfolio", "GET", "/api/v1/portfolios", None),
]


@pytest.mark.parametrize(
    "router_tag,method,path,body",
    AUTH_REQUIRED_ROUTES,
    ids=[f"{r}::{m} {p}" for r, m, p, _ in AUTH_REQUIRED_ROUTES],
)
def test_anonymous_rejected_on_auth_required_routes(
    router_tag: str,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    """Anonymous requests MUST be rejected with HTTP 401 or 403."""
    kwargs: dict[str, Any] = {}
    if body is not None:
        kwargs["json"] = body
    resp = client.request(method, path, **kwargs)
    assert resp.status_code in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_403_FORBIDDEN,
    ), (
        f"[{router_tag}] {method} {path} allowed anonymous access "
        f"(HTTP {resp.status_code}). Expected 401 or 403."
    )


# ---------------------------------------------------------------------------
# 3. USER ISOLATION — user_b must NOT see user_a's data
# ---------------------------------------------------------------------------


def test_user_b_cannot_read_user_a_profile(token_b: str, memory_user_repositories: None) -> None:
    """user_b requesting user_a's /users/{id} must get 404 (enforced by user isolation)."""
    _seed_users()
    resp = client.get(f"/api/v1/users/{USER_A_ID}", headers=_auth(token_b))
    assert resp.status_code == status.HTTP_404_NOT_FOUND, (
        f"user_b could read user_a's profile (HTTP {resp.status_code}). "
        "Cross-user data access must be rejected."
    )


def test_user_a_can_read_own_profile(token_a: str, memory_user_repositories: None) -> None:
    """user_a can retrieve their own /users/{id}."""
    _seed_users()
    resp = client.get(f"/api/v1/users/{USER_A_ID}", headers=_auth(token_a))
    assert resp.status_code == status.HTTP_200_OK, (
        f"user_a could not read their own profile (HTTP {resp.status_code})"
    )


def test_user_b_cannot_read_user_a_goal(token_a: str, token_b: str) -> None:
    """Create a goal under user_a, then verify user_b cannot retrieve it."""
    # Create goal as user_a
    goal_body = {
        "title": "User A Secret Goal",
        "target_amount": 100000.0,
        "current_amount": 1000.0,
        "horizon_years": 10,
        "monthly_contribution": 800.0,
        "expected_annual_return_pct": 8.0,
    }
    create_resp = client.post("/api/v1/goals", json=goal_body, headers=_auth(token_a))
    assert create_resp.status_code == status.HTTP_200_OK, (
        "Goal setup failed; isolation must not be skipped: "
        f"HTTP {create_resp.status_code}: {create_resp.text}"
    )

    response_data = create_resp.json()
    assert isinstance(response_data, dict) and isinstance(response_data.get("data"), dict), (
        f"Goal creation response has no data object: {response_data!r}"
    )
    data = response_data["data"]
    goal_id = data.get("goal_id")
    assert isinstance(goal_id, str) and goal_id, (
        f"Goal creation response has no goal_id: {response_data!r}"
    )

    own_resp = client.get(f"/api/v1/goals/{goal_id}", headers=_auth(token_a))
    assert own_resp.status_code == status.HTTP_200_OK, (
        f"user_a could not read their seeded goal (HTTP {own_resp.status_code})"
    )
    own_data = own_resp.json().get("data")
    assert isinstance(own_data, dict) and own_data.get("goal_id") == goal_id

    # user_b attempts to fetch user_a's goal
    read_resp = client.get(f"/api/v1/goals/{goal_id}", headers=_auth(token_b))
    assert read_resp.status_code == status.HTTP_404_NOT_FOUND, (
        f"user_b retrieved user_a's goal (HTTP {read_resp.status_code}). "
        "Cross-user goal access must be rejected."
    )


def test_user_a_can_access_own_goals(token_a: str) -> None:
    """user_a listing their own goals must not be rejected with 401/403."""
    resp = client.get("/api/v1/goals", headers=_auth(token_a))
    assert resp.status_code not in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_403_FORBIDDEN,
    ), f"user_a was rejected accessing their own goals (HTTP {resp.status_code})"


def test_user_b_privacy_consent_is_isolated(token_a: str, token_b: str) -> None:
    """user_b's privacy consent history is isolated from user_a's."""
    from app.routers import privacy
    from app.schemas.sprint5_privacy_spending import ConsentAuditRecord

    privacy._audit_history[str(USER_A_ID)] = [
        ConsentAuditRecord(
            consent_version="user-a-consent.v1",
            granted_at="2026-09-01T10:00:00Z",
            is_active=True,
        )
    ]
    privacy._audit_history[str(USER_B_ID)] = [
        ConsentAuditRecord(
            consent_version="user-b-consent.v1",
            granted_at="2026-09-02T10:00:00Z",
            is_active=True,
        )
    ]
    resp_a = client.get("/api/v1/privacy/consent", headers=_auth(token_a))
    resp_b = client.get("/api/v1/privacy/consent", headers=_auth(token_b))

    assert resp_a.status_code == status.HTTP_200_OK
    assert resp_b.status_code == status.HTTP_200_OK
    consent_a = resp_a.json()["data"]
    consent_b = resp_b.json()["data"]
    assert consent_a["is_consent_active"] is True
    assert consent_b["is_consent_active"] is True
    assert consent_a["audit_history"][0]["consent_version"] == "user-a-consent.v1"
    assert consent_b["audit_history"][0]["consent_version"] == "user-b-consent.v1"
    assert consent_a["audit_history"] != consent_b["audit_history"]

    revoke_b = client.post(
        "/api/v1/privacy/action",
        json={"action": "REVOKE_CONSENT", "confirm_explicit": True},
        headers=_auth(token_b),
    )
    assert revoke_b.status_code == status.HTTP_200_OK
    unchanged_a = client.get("/api/v1/privacy/consent", headers=_auth(token_a))
    revoked_b = client.get("/api/v1/privacy/consent", headers=_auth(token_b))
    assert unchanged_a.json()["data"]["is_consent_active"] is True
    assert revoked_b.json()["data"]["is_consent_active"] is False

    assert unchanged_a.status_code == revoked_b.status_code == status.HTTP_200_OK
    assert unchanged_a.json()["data"]["audit_history"][0]["consent_version"] == (
        "user-a-consent.v1"
    )
    assert revoked_b.json()["data"]["audit_history"][0]["consent_version"] == ("user-b-consent.v1")


def test_profile_mutations_are_user_scoped(
    token_a: str, token_b: str, memory_user_repositories: None
) -> None:
    """Each identity can mutate its own profile without changing the other profile."""
    _seed_users()
    initial_a = client.get("/api/v1/users/me/profile", headers=_auth(token_a))
    initial_b = client.get("/api/v1/users/me/profile", headers=_auth(token_b))
    assert initial_a.status_code == initial_b.status_code == status.HTTP_200_OK
    original_b_name = initial_b.json()["data"]["name"]

    update_a = client.put(
        "/api/v1/users/me/profile",
        json={"name": "User A updated"},
        headers=_auth(token_a),
    )
    assert update_a.status_code == status.HTTP_200_OK
    assert update_a.json()["data"]["name"] == "User A updated"

    update_b = client.put(
        "/api/v1/users/me/profile",
        json={"name": "User B updated"},
        headers=_auth(token_b),
    )
    assert update_b.status_code == status.HTTP_200_OK
    assert update_b.json()["data"]["name"] == "User B updated"

    final_a = client.get("/api/v1/users/me/profile", headers=_auth(token_a))
    final_b = client.get("/api/v1/users/me/profile", headers=_auth(token_b))
    assert final_a.status_code == final_b.status_code == status.HTTP_200_OK
    assert final_a.json()["data"]["name"] == "User A updated"
    assert final_b.json()["data"]["name"] == "User B updated"
    assert original_b_name != final_b.json()["data"]["name"]
    assert client.get(f"/api/v1/users/{USER_A_ID}", headers=_auth(token_b)).status_code == (
        status.HTTP_404_NOT_FOUND
    )


def test_owned_resource_isolation_for_spending_alerts_watchlists_and_portfolios(
    token_a: str,
    token_b: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """Mutations and records from one principal never appear under another principal."""
    from app.repositories.spending_repository import spending_repository
    from app.services.portfolio_service import portfolio_service

    monkeypatch.setattr(spending_repository, "db_path", tmp_path / "matrix-spending.sqlite3")
    watchlist_repository = WatchlistRepository(tmp_path / "matrix-isolation-watchlists.sqlite3")
    watchlist_service = WatchlistService(watchlist_repository)
    monkeypatch.setitem(
        app.dependency_overrides,
        watchlists_router._get_service,
        lambda: watchlist_service,
    )

    transactions_a = spending_repository.list_transactions(str(USER_A_ID))
    transactions_b = spending_repository.list_transactions(str(USER_B_ID))
    assert transactions_a and transactions_b
    correction_a = client.post(
        "/api/v1/spending/correct-category",
        json={"transaction_id": "tx-001", "corrected_category": "User A only"},
        headers=_auth(token_a),
    )
    assert correction_a.status_code == status.HTTP_200_OK
    assert correction_a.json()["data"]["category"] == "User A only"
    after_a = spending_repository.list_transactions(str(USER_A_ID))
    after_b = spending_repository.list_transactions(str(USER_B_ID))
    assert next(tx for tx in after_a if tx.transaction_id == "tx-001").category == "User A only"
    assert next(tx for tx in after_b if tx.transaction_id == "tx-001").category == "Groceries"

    alert_resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "rule_name": "User A private rule",
            "condition_type": "PRICE_THRESHOLD",
            "target_symbol_or_goal": "MATRIXA",
            "comparison_operator": "GT",
            "threshold_value": 123.0,
            "cooldown_minutes": 60,
        },
        headers=_auth(token_a),
    )
    assert alert_resp.status_code == status.HTTP_200_OK
    rule_id = alert_resp.json()["data"]["rule_id"]
    rules_b = client.get("/api/v1/alerts/rules", headers=_auth(token_b))
    assert rules_b.status_code == status.HTTP_200_OK
    assert rule_id not in {rule["rule_id"] for rule in rules_b.json()["data"]}
    assert (
        client.delete(f"/api/v1/alerts/rules/{rule_id}", headers=_auth(token_b)).status_code
        == status.HTTP_404_NOT_FOUND
    )

    watchlist_name = f"User A private {uuid.uuid4().hex[:8]}"
    watchlist_resp = client.post(
        "/api/v1/watchlists",
        json={"name": watchlist_name},
        headers=_auth(token_a),
    )
    assert watchlist_resp.status_code == status.HTTP_201_CREATED, watchlist_resp.text
    watchlist_id = watchlist_resp.json()["data"]["watchlist_id"]
    own_watchlist = client.get(f"/api/v1/watchlists/{watchlist_id}", headers=_auth(token_a))
    assert own_watchlist.status_code == status.HTTP_200_OK
    assert own_watchlist.json()["data"]["name"] == watchlist_name
    assert (
        client.get(f"/api/v1/watchlists/{watchlist_id}", headers=_auth(token_b)).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        client.put(
            f"/api/v1/watchlists/{watchlist_id}",
            json={"name": "User B overwrite"},
            headers=_auth(token_b),
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    portfolio_service.repo.clear()
    portfolio_resp = client.post(
        "/api/v1/portfolios",
        json={"name": "User A private portfolio"},
        headers=_auth(token_a),
    )
    assert portfolio_resp.status_code == status.HTTP_201_CREATED
    portfolio_id = portfolio_resp.json()["data"]["portfolio_id"]
    own_portfolio = client.get(f"/api/v1/portfolios/{portfolio_id}", headers=_auth(token_a))
    assert own_portfolio.status_code == status.HTTP_200_OK
    assert own_portfolio.json()["data"]["name"] == "User A private portfolio"
    assert (
        client.get(f"/api/v1/portfolios/{portfolio_id}", headers=_auth(token_b)).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        client.put(
            f"/api/v1/portfolios/{portfolio_id}",
            json={"name": "User B overwrite"},
            headers=_auth(token_b),
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )
    portfolio_service.repo.clear()


# ---------------------------------------------------------------------------
# 4. ADMIN-ONLY ROUTES
# ---------------------------------------------------------------------------

ADMIN_ONLY_ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    # ops: toggle feature flag
    ("POST", "/api/v1/ops/flags/FEATURE_AI_ASSISTANT/toggle", None),
    # release: submit UAT signoff
    (
        "POST",
        "/api/v1/release/uat-signoffs",
        {
            "stakeholder_name": "Security Reviewer",
            "role": "QA Lead",
            "decision": "APPROVED",
            "comments": "Auth matrix verified",
            "checklist_verified": True,
        },
    ),
]


@pytest.mark.parametrize(
    "method,path,body",
    ADMIN_ONLY_ROUTES,
    ids=[f"{m} {p}" for m, p, _ in ADMIN_ONLY_ROUTES],
)
def test_anonymous_rejected_from_admin_routes(
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    """Anonymous requests to admin-only routes MUST get 401 or 403."""
    kwargs: dict[str, Any] = {}
    if body:
        kwargs["json"] = body
    resp = client.request(method, path, **kwargs)
    assert resp.status_code in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_403_FORBIDDEN,
    ), f"Admin route {method} {path} allowed anonymous access (HTTP {resp.status_code})"


@pytest.mark.parametrize(
    "method,path,body",
    ADMIN_ONLY_ROUTES,
    ids=[f"{m} {p}" for m, p, _ in ADMIN_ONLY_ROUTES],
)
def test_regular_user_rejected_from_admin_routes(
    method: str,
    path: str,
    body: dict[str, Any] | None,
    token_a: str,
) -> None:
    """Regular user (no admin role) MUST receive 403 on admin-only routes."""
    kwargs: dict[str, Any] = {"headers": _auth(token_a)}
    if body:
        kwargs["json"] = body
    resp = client.request(method, path, **kwargs)
    assert resp.status_code == status.HTTP_403_FORBIDDEN, (
        f"Regular user accessed admin route {method} {path} "
        f"(HTTP {resp.status_code}). Expected 403."
    )


@pytest.mark.parametrize(
    "method,path,body",
    ADMIN_ONLY_ROUTES,
    ids=[f"{m} {p}" for m, p, _ in ADMIN_ONLY_ROUTES],
)
def test_admin_user_permitted_on_admin_routes(
    method: str,
    path: str,
    body: dict[str, Any] | None,
    token_admin: str,
) -> None:
    """Admin user can perform the operation and receives its documented success status."""
    kwargs: dict[str, Any] = {"headers": _auth(token_admin)}
    if body:
        kwargs["json"] = body
    # POST /ops/flags/{key}/toggle requires ?enabled=true query param
    if path.endswith("/toggle"):
        kwargs["params"] = {"enabled": "true"}
    resp = client.request(method, path, **kwargs)
    expected_status = status.HTTP_200_OK if path.endswith("/toggle") else status.HTTP_201_CREATED
    assert resp.status_code == expected_status, (
        f"Admin route {method} {path} returned {resp.status_code}, "
        f"expected {expected_status}: {resp.text}"
    )
    if path.endswith("/toggle"):
        assert resp.json().get("success") is True
        assert resp.json()["data"]["enabled"] is True
        flags_resp = client.get("/api/v1/ops/flags", headers=_auth(token_admin))
        assert flags_resp.status_code == status.HTTP_200_OK
        flags = flags_resp.json()["data"]
        assert (
            next(flag for flag in flags if flag["flag_key"] == "FEATURE_AI_ASSISTANT")["enabled"]
            is True
        )
    else:
        assert resp.json()["stakeholder_name"] == "Security Reviewer"
        assert resp.json()["verified"] is True
        signoffs_resp = client.get("/api/v1/release/uat-signoffs", headers=_auth(token_admin))
        assert signoffs_resp.status_code == status.HTTP_200_OK
        assert any(item["stakeholder_name"] == "Security Reviewer" for item in signoffs_resp.json())


# ---------------------------------------------------------------------------
# 5. TOKEN INTEGRITY — tampered / expired tokens must be rejected
# ---------------------------------------------------------------------------


def test_tampered_token_rejected() -> None:
    """A token with a corrupted signature must be rejected with 401."""
    good_token = _make_token("test-user")
    bad_token = good_token[:-5] + "XXXXX"  # corrupt the signature
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_token}"})
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED, (
        f"Tampered token was accepted (HTTP {resp.status_code})"
    )


def test_expired_token_rejected() -> None:
    """A token with a negative expiry (already expired) must be rejected with 401."""
    expired_token = create_access_token(
        {"sub": "test-user", "user_id": "test-user", "roles": ["user"]},
        expires_delta=timedelta(seconds=-1),
    )
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED, (
        f"Expired token was accepted (HTTP {resp.status_code})"
    )


def test_missing_authorization_header_rejected() -> None:
    """A completely missing Authorization header on a protected route returns 401 or 403.

    The legacy LocalApplicationBoundaryMiddleware may return 403 before the
    JWT dependency has a chance to run; both 401 and 403 signal auth rejection.
    """
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_403_FORBIDDEN,
    ), f"Missing auth header accepted (HTTP {resp.status_code})"


def test_malformed_bearer_prefix_rejected() -> None:
    """A token with wrong prefix (Token vs Bearer) must be rejected with 401."""
    good_token = _make_token("test-user")
    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Token {good_token}"},
    )
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED, (
        f"Malformed Bearer prefix was accepted (HTTP {resp.status_code})"
    )


# ---------------------------------------------------------------------------
# 6. COMPLETE ROUTE INVENTORY AND FOUR-ACTOR MATRIX
# ---------------------------------------------------------------------------

RouteKey = tuple[str, str]

PUBLIC_ROUTE_KEYS: set[RouteKey] = {
    ("GET", "/"),
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
    ("GET", "/api/v1/capabilities"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/google/callback"),
    ("GET", "/api/v1/demo/error"),
    ("GET", "/api/v1/demo/error500"),
    ("POST", "/api/v1/risk/evaluate"),
    ("POST", "/api/v1/risk/explain"),
    ("POST", "/api/v1/risk/evaluate-and-explain"),
    ("GET", "/api/v1/risk-contract/questionnaire"),
    ("POST", "/api/v1/risk-contract/assessments"),
    ("POST", "/api/v1/onboarding-contract/consent"),
    ("POST", "/api/v1/onboarding-contract/profile"),
    ("POST", "/api/v1/onboarding-contract/complete"),
    ("POST", "/api/v1/local-auth/mock-login"),
    ("GET", "/api/v1/market/instruments"),
    ("GET", "/api/v1/market/quotes/{symbol}"),
    ("GET", "/api/v1/market/instruments/{symbol}/ohlcv"),
    ("GET", "/api/v1/market/calendar/{exchange}"),
    ("GET", "/api/v1/news"),
    ("GET", "/api/v1/news/tickers/{ticker}/sentiment"),
    ("POST", "/api/v1/suitability/allocation"),
    ("GET", "/api/v1/suitability/allocation/{risk_category}"),
    ("GET", "/openapi.json"),
    ("HEAD", "/openapi.json"),
    ("GET", "/docs"),
    ("HEAD", "/docs"),
    ("GET", "/docs/oauth2-redirect"),
    ("HEAD", "/docs/oauth2-redirect"),
    ("GET", "/redoc"),
    ("HEAD", "/redoc"),
}

USER_AUTH_ROUTE_KEYS: set[RouteKey] = {
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/users/me"),
    ("GET", "/api/v1/users"),
    ("GET", "/api/v1/users/{user_id}"),
    ("GET", "/api/v1/users/me/profile"),
    ("PUT", "/api/v1/users/me/profile"),
    ("GET", "/api/v1/risk/questions"),
    ("POST", "/api/v1/risk/assessments"),
    ("POST", "/api/v1/onboarding/complete"),
    ("GET", "/api/v1/local-auth/me"),
    ("POST", "/api/v1/local-auth/logout"),
    ("GET", "/api/v1/local-onboarding/state"),
    ("PUT", "/api/v1/local-onboarding/draft"),
    ("POST", "/api/v1/local-onboarding/consent"),
    ("POST", "/api/v1/local-onboarding/complete"),
    ("GET", "/api/v1/local-portfolios/instruments"),
    ("GET", "/api/v1/local-portfolios"),
    ("POST", "/api/v1/local-portfolios"),
    ("GET", "/api/v1/local-portfolios/{portfolio_id}"),
    ("PUT", "/api/v1/local-portfolios/{portfolio_id}"),
    ("DELETE", "/api/v1/local-portfolios/{portfolio_id}"),
    ("POST", "/api/v1/local-portfolios/{portfolio_id}/holdings"),
    ("GET", "/api/v1/local-portfolios/{portfolio_id}/holdings"),
    ("GET", "/api/v1/local-portfolios/{portfolio_id}/holdings/{holding_id}"),
    ("PUT", "/api/v1/local-portfolios/{portfolio_id}/holdings/{holding_id}"),
    ("DELETE", "/api/v1/local-portfolios/{portfolio_id}/holdings/{holding_id}"),
    ("GET", "/api/v1/local-portfolios/{portfolio_id}/metrics"),
    ("GET", "/api/v1/local-risk/questionnaire"),
    ("GET", "/api/v1/local-risk/draft"),
    ("PUT", "/api/v1/local-risk/draft"),
    ("POST", "/api/v1/local-risk/assessments"),
    ("GET", "/api/v1/local-risk/assessments"),
    ("GET", "/api/v1/local-risk/assessments/{assessment_id}"),
    ("GET", "/api/v1/local-market/instruments"),
    ("GET", "/api/v1/local-market/quotes/{instrument_id}"),
    ("GET", "/api/v1/local-watchlists"),
    ("POST", "/api/v1/local-watchlists"),
    ("GET", "/api/v1/local-watchlists/{watchlist_id}"),
    ("PUT", "/api/v1/local-watchlists/{watchlist_id}"),
    ("DELETE", "/api/v1/local-watchlists/{watchlist_id}"),
    ("PUT", "/api/v1/local-watchlists/{watchlist_id}/items/{instrument_id}"),
    ("DELETE", "/api/v1/local-watchlists/{watchlist_id}/items/{instrument_id}"),
    ("GET", "/api/v1/local-paper/account"),
    ("POST", "/api/v1/local-paper/account/open"),
    ("GET", "/api/v1/local-paper/account/ledger"),
    ("GET", "/api/v1/watchlists"),
    ("POST", "/api/v1/watchlists"),
    ("GET", "/api/v1/watchlists/{watchlist_id}"),
    ("PUT", "/api/v1/watchlists/{watchlist_id}"),
    ("DELETE", "/api/v1/watchlists/{watchlist_id}"),
    ("POST", "/api/v1/watchlists/{watchlist_id}/items"),
    ("GET", "/api/v1/watchlists/{watchlist_id}/items"),
    ("PUT", "/api/v1/watchlists/{watchlist_id}/items/{instrument_id}"),
    ("DELETE", "/api/v1/watchlists/{watchlist_id}/items/{instrument_id}"),
    ("GET", "/api/v1/portfolios"),
    ("POST", "/api/v1/portfolios"),
    ("GET", "/api/v1/portfolios/{portfolio_id}"),
    ("PUT", "/api/v1/portfolios/{portfolio_id}"),
    ("DELETE", "/api/v1/portfolios/{portfolio_id}"),
    ("POST", "/api/v1/portfolios/{portfolio_id}/holdings"),
    ("GET", "/api/v1/portfolios/{portfolio_id}/holdings"),
    ("PUT", "/api/v1/portfolios/{portfolio_id}/holdings/{holding_id}"),
    ("DELETE", "/api/v1/portfolios/{portfolio_id}/holdings/{holding_id}"),
    ("GET", "/api/v1/portfolios/{portfolio_id}/summary"),
    ("GET", "/api/v1/portfolios/{portfolio_id}/analytics"),
    ("GET", "/api/v1/paper/account"),
    ("GET", "/api/v1/paper/positions"),
    ("GET", "/api/v1/paper/orders"),
    ("POST", "/api/v1/paper/orders"),
    ("GET", "/api/v1/goals"),
    ("POST", "/api/v1/goals"),
    ("GET", "/api/v1/goals/{goal_id}"),
    ("PUT", "/api/v1/goals/{goal_id}"),
    ("DELETE", "/api/v1/goals/{goal_id}"),
    ("POST", "/api/v1/goals/{goal_id}/contributions"),
    ("GET", "/api/v1/goals/{goal_id}/contributions"),
    ("GET", "/api/v1/goals/{goal_id}/progress"),
    ("GET", "/api/v1/privacy/consent"),
    ("POST", "/api/v1/privacy/action"),
    ("GET", "/api/v1/privacy/export-bundle/{request_id}.json"),
    ("GET", "/api/v1/spending/transactions"),
    ("POST", "/api/v1/spending/correct-category"),
    ("GET", "/api/v1/spending/trends"),
    ("POST", "/api/v1/spending/imports"),
    ("GET", "/api/v1/learning/modules"),
    ("GET", "/api/v1/learning/modules/{module_id}"),
    ("GET", "/api/v1/learning/modules/{module_id}/lessons"),
    ("GET", "/api/v1/learning/lessons"),
    ("GET", "/api/v1/learning/lessons/{lesson_id}"),
    ("POST", "/api/v1/learning/lessons/{lesson_id}/complete"),
    ("GET", "/api/v1/learning/quizzes/{quiz_id}"),
    ("POST", "/api/v1/learning/quizzes/{quiz_id}/attempts"),
    ("POST", "/api/v1/learning/quizzes/{quiz_id}/submit"),
    ("GET", "/api/v1/learning/attempts/{attempt_id}"),
    ("GET", "/api/v1/learning/progress"),
    ("POST", "/api/v1/ai/chat"),
    ("GET", "/api/v1/ai/conversations"),
    ("GET", "/api/v1/ai/conversations/{conversation_id}"),
    ("POST", "/api/v1/ai/feedback"),
    ("GET", "/api/v1/ai/feedback"),
    ("GET", "/api/v1/alerts/rules"),
    ("POST", "/api/v1/alerts/rules"),
    ("DELETE", "/api/v1/alerts/rules/{rule_id}"),
    ("GET", "/api/v1/alerts/notifications"),
    ("GET", "/api/v1/alerts/events"),
    ("GET", "/api/v1/alerts/preferences"),
    ("PATCH", "/api/v1/alerts/preferences"),
    ("PATCH", "/api/v1/alerts/rules/" + "{rule_id}"),
    ("POST", "/api/v1/alerts/notifications/{notif_id}/read"),
    ("GET", "/api/v1/ops/observability"),
    ("GET", "/api/v1/ops/flags"),
    ("GET", "/api/v1/ops/preflight"),
    ("GET", "/api/v1/release/manifest"),
    ("GET", "/api/v1/release/uat-signoffs"),
    ("GET", "/api/v1/release/dr-drill"),
    ("GET", "/api/v1/release/handover"),
    ("POST", "/api/v1/suitability/rebalance"),
    ("POST", "/api/v1/simulations"),
    ("GET", "/api/v1/simulations"),
    ("GET", "/api/v1/simulations/{run_id}"),
    ("DELETE", "/api/v1/simulations/{run_id}"),
    ("GET", "/api/v1/retirement/plans"),
    ("POST", "/api/v1/retirement/plans"),
    ("GET", "/api/v1/retirement/plans/{plan_id}"),
    ("DELETE", "/api/v1/retirement/plans/{plan_id}"),
    ("GET", "/api/v1/twin"),
    ("POST", "/api/v1/twin/what-if"),
}

FRAUD_USER_AUTH_ROUTE_KEYS: set[RouteKey] = {
    ("GET", "/api/v1/fraud/feedback"),
    ("GET", "/api/v1/fraud/feedback/{feedback_id}"),
    ("POST", "/api/v1/fraud/analyze"),
    ("POST", "/api/v1/fraud/feedback"),
}
registered_app_routes = {
    (method.upper(), route.path)
    for route in app.routes
    if getattr(route, "path", None) and getattr(route, "methods", None)
    for method in route.methods
}
USER_AUTH_ROUTE_KEYS.update(FRAUD_USER_AUTH_ROUTE_KEYS & registered_app_routes)

ADMIN_ONLY_ROUTE_KEYS: set[RouteKey] = {
    ("POST", "/api/v1/ops/flags/{flag_key}/toggle"),
    ("POST", "/api/v1/release/uat-signoffs"),
}

ROUTE_ACCESS: dict[RouteKey, str] = {
    **dict.fromkeys(PUBLIC_ROUTE_KEYS, "public"),
    **dict.fromkeys(USER_AUTH_ROUTE_KEYS, "user"),
    **dict.fromkeys(ADMIN_ONLY_ROUTE_KEYS, "admin"),
}

assert not (PUBLIC_ROUTE_KEYS & USER_AUTH_ROUTE_KEYS)
assert not (PUBLIC_ROUTE_KEYS & ADMIN_ONLY_ROUTE_KEYS)
assert not (USER_AUTH_ROUTE_KEYS & ADMIN_ONLY_ROUTE_KEYS)


@pytest.fixture(scope="module")
def local_matrix_personas(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[TestClient, dict[str, str]]:
    """Provide isolated, onboarded local identities for local-app route probes."""
    local_app = create_app(
        Settings(
            local_app_enabled=True,
            local_db_path=tmp_path_factory.mktemp("auth-matrix") / "local.sqlite3",
            app_persistence="sqlite",
        )
    )
    local_client = TestClient(local_app, raise_server_exceptions=False)

    profile = {
        "profile_schema_version": "profile.v1",
        "display_name": "Matrix learner",
        "experience_level": "beginner",
    }
    consent = {"consent_version": "consent.v1", "consent_given": True}
    complete = {"consent_version": "consent.v1", "profile_schema_version": "profile.v1"}

    try:
        for alias in ("learner-a", "learner-b"):
            login = local_client.post("/api/v1/local-auth/mock-login", json={"alias": alias})
            assert login.status_code == status.HTTP_200_OK, (
                f"Local actor setup failed for {alias}: {login.status_code} {login.text}"
            )
            headers = _auth(login.json()["data"]["access_token"])
            assert (
                local_client.put(
                    "/api/v1/local-onboarding/draft", json=profile, headers=headers
                ).status_code
                == status.HTTP_200_OK
            )
            assert (
                local_client.post(
                    "/api/v1/local-onboarding/consent", json=consent, headers=headers
                ).status_code
                == status.HTTP_200_OK
            )
            assert (
                local_client.post(
                    "/api/v1/local-onboarding/complete", json=complete, headers=headers
                ).status_code
                == status.HTTP_200_OK
            )
        yield local_client, {"user_a": "learner-a", "user_b": "learner-b"}
    finally:
        local_client.close()


@pytest.fixture(scope="module")
def matrix_client() -> Iterator[TestClient]:
    matrix_app = create_app(
        Settings(
            app_persistence="sqlite",
            rate_limit_requests_per_window=100_000,
            auth_rate_limit_requests_per_window=10_000,
        )
    )
    with TestClient(matrix_app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def paper_matrix_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, matrix_client: TestClient
) -> Iterator[TestClient]:
    matrix_app = matrix_client.app
    monkeypatch.setattr(users_router, "user_repository", user_repository)
    monkeypatch.setattr(profile_service, "user_repository", user_repository)
    if FRAUD_USER_AUTH_ROUTE_KEYS & ROUTE_ACCESS.keys():
        import importlib

        fraud_router = importlib.import_module("app.routers.fraud")
        monkeypatch.setattr(fraud_router, "fraud_repository", MatrixFraudRepository())
    repository = MemoryPaperTradingRepository()
    service = PaperTradingService(
        repository,
        FixedPaperQuotes(price=125.5),
        Settings(
            paper_trading_initial_cash=Decimal("1000.00"),
            paper_trading_fee_bps=10,
        ),
        clock=lambda: datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc),
        market_open=lambda _exchange, _now: True,
    )
    matrix_app.dependency_overrides[get_paper_trading_service] = lambda: service
    matrix_app.dependency_overrides[get_twin_service] = lambda: TwinService(
        portfolio_source=portfolio_service,
        paper_source=service,
        spending_source=spending_repository,
    )
    matrix_app.dependency_overrides[watchlists_router._get_service] = lambda: WatchlistService(
        WatchlistRepository(tmp_path / "matrix-watchlists.sqlite3")
    )

    class MatrixNewsStore:
        _rows = [
            {
                "article_id": "matrix-news-aapl-1",
                "title": "Apple quarterly update",
                "summary": "Educational market coverage.",
                "url": "https://news.example/aapl-1",
                "source": "Matrix Wire",
                "ticker": "AAPL",
                "published_at": datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc),
                "sentiment_label": "positive",
                "sentiment_model_version": "finbert:ProsusAI/finbert",
                "sentiment_scored_at": datetime(2026, 11, 20, 12, 5, tzinfo=timezone.utc),
            }
        ]

        def list_news(
            self,
            *,
            ticker: str | None,
            label: str | None,
            limit: int,
            offset: int,
            require_sentiment: bool = False,
        ) -> tuple[list[dict[str, Any]], int]:
            filtered = [
                row
                for row in self._rows
                if (ticker is None or row["ticker"] == ticker)
                and (label is None or row["sentiment_label"] == label)
                and (not require_sentiment or row["sentiment_label"] is not None)
            ]
            return filtered[offset : offset + limit], len(filtered)

    matrix_app.dependency_overrides[news_router.get_news_store] = lambda: MatrixNewsStore()

    def execute_matrix_query(query: str, _params: dict[str, Any]) -> list[dict[str, Any]]:
        if "finex_dev.market.prices" in query:
            return [
                {
                    "timestamp": datetime(2026, 10, 1, tzinfo=timezone.utc),
                    "open": Decimal("100.00"),
                    "high": Decimal("105.00"),
                    "low": Decimal("99.00"),
                    "close": Decimal("102.00"),
                    "volume": 1000,
                }
            ]
        return []

    monkeypatch.setattr(market_router, "execute_query", execute_matrix_query)
    try:
        yield matrix_client
    finally:
        matrix_app.dependency_overrides.pop(get_paper_trading_service, None)
        matrix_app.dependency_overrides.pop(get_twin_service, None)
        matrix_app.dependency_overrides.pop(watchlists_router._get_service, None)
        matrix_app.dependency_overrides.pop(news_router.get_news_store, None)


def _fresh_local_headers(local_client: TestClient, alias: str) -> dict[str, str]:
    response = local_client.post("/api/v1/local-auth/mock-login", json={"alias": alias})
    assert response.status_code == status.HTTP_200_OK, (
        f"Local matrix login failed for {alias}: {response.status_code} {response.text}"
    )
    headers = _auth(response.json()["data"]["access_token"])
    profile = {
        "profile_schema_version": "profile.v1",
        "display_name": "Matrix learner",
        "experience_level": "beginner",
    }
    consent = {"consent_version": "consent.v1", "consent_given": True}
    complete = {"consent_version": "consent.v1", "profile_schema_version": "profile.v1"}
    for response in (
        local_client.put("/api/v1/local-onboarding/draft", json=profile, headers=headers),
        local_client.post("/api/v1/local-onboarding/consent", json=consent, headers=headers),
        local_client.post("/api/v1/local-onboarding/complete", json=complete, headers=headers),
    ):
        assert response.status_code == status.HTTP_200_OK, (
            f"Local actor onboarding failed for {alias}: {response.status_code} {response.text}"
        )
    return headers


def _schema_value(
    schema: dict[str, Any],
    openapi: dict[str, Any],
    *,
    field_name: str = "",
    actor: str = "matrix",
) -> Any:
    """Create bounded, valid-shaped request values from the route's OpenAPI schema."""
    if "$ref" in schema:
        ref = schema["$ref"].split("/")
        resolved: Any = openapi
        for part in ref[1:]:
            resolved = resolved[part]
        return _schema_value(resolved, openapi, field_name=field_name, actor=actor)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "allOf" in schema:
        merged: dict[str, Any] = {}
        for component in schema["allOf"]:
            value = _schema_value(component, openapi, field_name=field_name, actor=actor)
            if isinstance(value, dict):
                merged.update(value)
        return merged
    for union_key in ("anyOf", "oneOf"):
        if union_key in schema:
            choices = [item for item in schema[union_key] if item.get("type") != "null"]
            return _schema_value(choices[0], openapi, field_name=field_name, actor=actor)

    schema_type = schema.get("type")
    if schema_type == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        required = set(schema.get("required", []))
        value: dict[str, Any] = {}
        for name, child in properties.items():
            if name in required:
                value[name] = _schema_value(child, openapi, field_name=name, actor=actor)
        return value
    if schema_type == "array":
        minimum = schema.get("minItems", 0)
        if minimum == 0:
            return []
        item = _schema_value(schema.get("items", {}), openapi, field_name=field_name, actor=actor)
        return [item for _ in range(minimum)]
    if schema_type == "boolean":
        return True
    if schema_type in {"integer", "number"}:
        is_integer = schema_type == "integer"
        if "default" in schema:
            value = schema["default"]
            return int(value) if is_integer else value
        if "minimum" in schema:
            value = schema["minimum"]
            return int(value) if is_integer else value
        if "exclusiveMinimum" in schema:
            value = schema["exclusiveMinimum"] + 1
            return int(value) if is_integer else value
        if "maximum" in schema:
            value = min(1, schema["maximum"])
            return int(value) if is_integer else value
        return 1
    if schema_type == "string" or "format" in schema:
        if "default" in schema:
            return schema["default"]
        if "example" in schema:
            return schema["example"]
        if "examples" in schema:
            return schema["examples"][0]
        fmt = schema.get("format")
        if fmt == "email":
            return f"matrix-{actor}-{uuid.uuid4().hex[:8]}@example.com"
        if fmt == "date":
            return "2026-10-01"
        if fmt == "date-time":
            return "2026-10-01T12:00:00Z"
        if fmt == "uuid":
            return str(uuid.uuid4())
        values = {
            "action": "EXPORT",
            "alias": "learner-a",
            "comments": "Authorization matrix operation",
            "decision": "APPROVED",
            "display_name": "Matrix user",
            "exchange": "NYSE",
            "experience_level": "beginner",
            "message": "Explain diversification.",
            "name": f"Matrix {actor}",
            "password": "Finex-Matrix-Test-2026!",
            "confirm_password": "Finex-Matrix-Test-2026!",
            "role": "QA Lead",
            "token": "invalid-matrix-token",
            "version": "v1.0",
        }
        value = values.get(field_name, f"matrix-{field_name or 'value'}")
        return value[: max(1, schema.get("maxLength", len(value)))]
    return None


def _route_path(path: str) -> str:
    path_values = {
        "user_id": "999999",
        "symbol": "AAPL",
        "exchange": "NYSE",
        "risk_category": "MODERATE",
        "flag_key": "FEATURE_AI_ASSISTANT",
        "portfolio_id": "ba8f1b1f-e715-45bc-9d26-e219c2a2eb94",
        "watchlist_id": "c0b8947b-8cec-4db4-b743-8d16dbf105b0",
        "holding_id": "45c9ad29-e83f-4aa9-93cf-5e76e71f814c",
        "assessment_id": "290cb6fa-cf49-4c79-8eac-9b79211c401e",
        "instrument_id": "AAPL",
        "ticker": "AAPL",
    }

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if path.startswith("/api/v1/local-market/quotes/"):
            return "SYN:SPY"
        if path.startswith("/api/v1/local-watchlists/") and name == "instrument_id":
            return "SYN:AAPL"
        return path_values.get(name, f"matrix-missing-{name}")

    return re.sub(r"\{([^}]+)\}", replace, path)


def _request_arguments(
    method: str,
    path: str,
    operation: dict[str, Any],
    openapi: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    risk_answers = [
        {"question_id": f"{group}{index}", "answer_code": f"{group}{index}_C"}
        for group in ("W", "C")
        for index in range(1, 6)
    ]
    legacy_answers = [
        {"question_id": f"{group}{index}", "answer_id": f"{group}{index}_C"}
        for group in ("W", "C")
        for index in range(1, 6)
    ]
    body_overrides: dict[RouteKey, dict[str, Any]] = {
        ("POST", "/api/v1/auth/google/callback"): {"id_token": "invalid-matrix-token"},
        ("POST", "/api/v1/fraud/analyze"): {
            "message": "Your account is secure. No action is required."
        },
        ("POST", "/api/v1/risk/evaluate"): {"answers": risk_answers},
        ("POST", "/api/v1/risk/explain"): {"answers": risk_answers},
        ("POST", "/api/v1/risk/evaluate-and-explain"): {"answers": risk_answers},
        (
            "POST",
            "/api/v1/risk/assessments",
        ): {"questionnaire_version": "v1", "answers": legacy_answers},
        (
            "POST",
            "/api/v1/risk-contract/assessments",
        ): next(
            fixture["request"]
            for fixture in S2Dat01FixtureProvider().list_fixtures()
            if fixture["kind"] == "valid"
        ),
        (
            "POST",
            "/api/v1/onboarding-contract/consent",
        ): {"consent_version": "consent.v1", "consent_given": True},
        (
            "POST",
            "/api/v1/onboarding-contract/profile",
        ): {
            "profile_schema_version": "profile.v1",
            "display_name": "Matrix user",
            "experience_level": "beginner",
        },
        (
            "POST",
            "/api/v1/onboarding-contract/complete",
        ): {"consent_version": "consent.v1", "profile_schema_version": "profile.v1"},
        ("POST", "/api/v1/suitability/allocation"): {"risk_category": "MODERATE"},
        (
            "POST",
            "/api/v1/suitability/rebalance",
        ): {
            "risk_category": "CONSERVATIVE",
            "current_allocation": [
                {"asset_class": "EQUITY", "weight": 0.5},
                {"asset_class": "FIXED_INCOME", "weight": 0.3},
                {"asset_class": "CASH", "weight": 0.2},
            ],
            "portfolio_value": 100000.0,
        },
        (
            "POST",
            "/api/v1/twin/what-if",
        ): {
            "initial_value": 1000.0,
            "annualized_return": 0.02,
            "annualized_volatility": 0.1,
            "horizon_months": 12,
            "num_paths": 8,
            "seed": 42,
            "currency": "USD",
            "events": [],
        },
        ("PUT", "/api/v1/goals/{goal_id}"): {"title": "Updated matrix goal"},
        (
            "POST",
            "/api/v1/spending/correct-category",
        ): {"transaction_id": "tx-001", "corrected_category": "Matrix"},
        (
            "POST",
            "/api/v1/paper/orders",
        ): {
            "instrument_id": "SPY",
            "exchange": "NYSE",
            "side": "BUY",
            "quantity": 1,
            "idempotency_key": f"matrix-{actor}-{uuid.uuid4().hex}",
        },
        (
            "PUT",
            "/api/v1/local-onboarding/draft",
        ): {
            "profile_schema_version": "profile.v1",
            "display_name": "Matrix user",
            "experience_level": "beginner",
        },
        (
            "POST",
            "/api/v1/local-onboarding/consent",
        ): {"consent_version": "consent.v1", "consent_given": True},
        (
            "POST",
            "/api/v1/local-onboarding/complete",
        ): {"consent_version": "consent.v1", "profile_schema_version": "profile.v1"},
        (
            "PUT",
            "/api/v1/local-risk/draft",
        ): {
            "questionnaire_id": "risk_questionnaire_v1",
            "questionnaire_version": "v1",
            "answers": risk_answers,
        },
        (
            "POST",
            "/api/v1/local-risk/assessments",
        ): {
            "questionnaire_id": "risk_questionnaire_v1",
            "questionnaire_version": "v1",
            "answers": risk_answers,
            "idempotency_key": str(uuid.uuid4()),
        },
        (
            "POST",
            "/api/v1/local-paper/account/open",
        ): {"foundation_version": "market_foundation.v1", "currency": "USD"},
        (
            "POST",
            "/api/v1/local-portfolios",
        ): {
            "portfolio_version": "portfolio.v1",
            "name": f"Matrix {actor}",
            "description": None,
            "currency": "USD",
        },
        (
            "POST",
            "/api/v1/local-portfolios/{portfolio_id}/holdings",
        ): {
            "holding_version": "holding.v1",
            "instrument_id": "SYN:AAPL",
            "quantity": "1.000000",
            "average_cost": "100.0000",
            "currency": "USD",
        },
        (
            "PUT",
            "/api/v1/local-portfolios/{portfolio_id}",
        ): {
            "portfolio_version": "portfolio.v1",
            "name": "Matrix updated",
            "description": None,
            "currency": "USD",
        },
        (
            "PUT",
            "/api/v1/local-portfolios/{portfolio_id}/holdings/{holding_id}",
        ): {
            "holding_version": "holding.v1",
            "quantity": "1.000000",
            "average_cost": "100.0000",
            "currency": "USD",
        },
        ("POST", "/api/v1/local-watchlists"): {"name": f"Matrix {actor}"},
        ("PATCH", "/api/v1/alerts/preferences"): {"in_app_enabled": True},
        ("PATCH", "/api/v1/alerts/rules/{rule_id}"): {"is_active": True},
        (
            "PUT",
            "/api/v1/local-watchlists/{watchlist_id}",
        ): {"name": "Matrix updated"},
    }
    if (method, path) == ("POST", "/api/v1/release/uat-signoffs"):
        kwargs["json"] = {
            "stakeholder_name": f"Matrix {actor}",
            "role": "QA Lead",
            "decision": "APPROVED",
            "comments": "Route matrix verification",
            "checklist_verified": True,
        }
    elif (method, path) in body_overrides:
        kwargs["json"] = body_overrides[(method, path)]
    elif (method, path) == ("POST", "/api/v1/spending/imports"):
        kwargs["files"] = {
            "file": (
                "matrix.csv",
                b"date,description,amount,category\n2026-10-01,Matrix shop,12.00,Shopping\n",
                "text/csv",
            )
        }
    elif "requestBody" in operation:
        content = operation["requestBody"].get("content", {})
        media_type = next(iter(content), None)
        if media_type:
            schema = content[media_type].get("schema", {})
            if media_type == "multipart/form-data":
                if "$ref" in schema:
                    ref = schema["$ref"].split("/")
                    resolved: Any = openapi
                    for part in ref[1:]:
                        resolved = resolved[part]
                    schema = resolved
                properties = schema.get("properties", {})
                file_field = next(
                    (name for name, value in properties.items() if value.get("format") == "binary"),
                    None,
                )
                if file_field:
                    kwargs["files"] = {
                        file_field: (
                            "matrix.csv",
                            (
                                b"date,description,amount,category\n"
                                b"2026-10-01,Matrix shop,12.00,Shopping\n"
                            ),
                            "text/csv",
                        )
                    }
            else:
                kwargs["json"] = _schema_value(schema, openapi, actor=actor)

    query: dict[str, Any] = {}
    for parameter in operation.get("parameters", []):
        if parameter.get("in") == "query" and (
            parameter.get("required") or parameter["name"] == "enabled"
        ):
            query[parameter["name"]] = _schema_value(
                parameter.get("schema", {}), openapi, field_name=parameter["name"], actor=actor
            )
    if path.endswith("/toggle"):
        query["enabled"] = True
    if query:
        kwargs["params"] = query
    return kwargs


def _success_status(operation: dict[str, Any]) -> int:
    for code in operation.get("responses", {}):
        if code.isdigit() and code.startswith("2"):
            return int(code)
    return status.HTTP_200_OK


def test_route_inventory_is_explicit_and_complete() -> None:
    """Fail if a registered method/path is missing from the explicit access policy."""
    openapi = app.openapi()
    schema_routes = {
        (method.upper(), path)
        for path, operations in openapi["paths"].items()
        for method in operations
        if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}
    }
    framework_routes = {
        (method.upper(), route.path)
        for route in app.routes
        if getattr(route, "path", None) and getattr(route, "methods", None)
        for method in route.methods
    }
    registered_routes = schema_routes | framework_routes
    assert registered_routes == set(ROUTE_ACCESS), (
        f"Route inventory drift: unclassified={sorted(registered_routes - set(ROUTE_ACCESS))}; "
        f"stale={sorted(set(ROUTE_ACCESS) - registered_routes)}"
    )
    assert set(ROUTE_ACCESS.values()) == {"public", "user", "admin"}


@pytest.mark.parametrize(
    "method,path,access",
    [(method, path, access) for (method, path), access in sorted(ROUTE_ACCESS.items())],
    ids=[f"{method} {path}" for method, path in sorted(ROUTE_ACCESS)],
)
def test_every_route_against_anonymous_user_a_user_b_and_admin(
    method: str,
    path: str,
    access: str,
    token_a: str,
    token_b: str,
    token_admin: str,
    local_matrix_personas: tuple[TestClient, dict[str, str]],
    paper_matrix_dependencies: TestClient,
) -> None:
    """Exercise all four actors against every registered method/path."""
    _seed_users()
    local_client, personas = local_matrix_personas
    openapi = paper_matrix_dependencies.app.openapi()
    route_client = local_client if path.startswith("/api/v1/local-") else paper_matrix_dependencies
    operation = openapi.get("paths", {}).get(path, {}).get(method.lower(), {})
    request_path = _route_path(path)
    actor_tokens = {
        "user_a": token_a,
        "user_b": token_b,
        "admin": token_admin,
    }
    if path.startswith("/api/v1/local-") and path != "/api/v1/local-auth/mock-login":
        actor_headers = {
            "user_a": _fresh_local_headers(local_client, personas["user_a"]),
            "user_b": _fresh_local_headers(local_client, personas["user_b"]),
            "admin": _auth(token_admin),
        }
    else:
        actor_headers = {actor: _auth(token) for actor, token in actor_tokens.items()}

    owned_watchlists: dict[str, str] = {}
    if path.startswith("/api/v1/watchlists/{watchlist_id}"):
        for actor in ("user_a", "user_b", "admin"):
            created = paper_matrix_dependencies.post(
                "/api/v1/watchlists",
                json={"name": f"Matrix {actor}"},
                headers=actor_headers[actor],
            )
            assert created.status_code == status.HTTP_201_CREATED, (
                f"Could not seed {actor}'s watchlist: {created.status_code} {created.text}"
            )
            owned_watchlists[actor] = created.json()["data"]["watchlist_id"]
        cross_user = paper_matrix_dependencies.get(
            f"/api/v1/watchlists/{owned_watchlists['user_a']}",
            headers=actor_headers["user_b"],
        )
        assert cross_user.status_code == status.HTTP_404_NOT_FOUND, (
            f"User B must not read User A's watchlist: {cross_user.status_code} {cross_user.text}"
        )

    owned_local_portfolios: dict[str, str] = {}
    owned_local_holdings: dict[str, str] = {}
    if path.startswith("/api/v1/local-portfolios/{portfolio_id}"):
        for actor in ("user_a", "user_b"):
            created = local_client.post(
                "/api/v1/local-portfolios",
                json={
                    "portfolio_version": "portfolio.v1",
                    "name": f"Matrix {actor}",
                    "description": None,
                    "currency": "USD",
                },
                headers=actor_headers[actor],
            )
            assert created.status_code == status.HTTP_201_CREATED, (
                f"Could not seed {actor}'s local portfolio: {created.status_code} {created.text}"
            )
            portfolio_id = created.json()["data"]["portfolio_id"]
            owned_local_portfolios[actor] = portfolio_id
            if "/{holding_id}" in path:
                holding = local_client.post(
                    f"/api/v1/local-portfolios/{portfolio_id}/holdings",
                    json={
                        "holding_version": "holding.v1",
                        "instrument_id": "SYN:AAPL",
                        "quantity": "1.000000",
                        "average_cost": "100.0000",
                        "currency": "USD",
                    },
                    headers=actor_headers[actor],
                )
                assert holding.status_code == status.HTTP_201_CREATED, (
                    f"Could not seed {actor}'s local holding: {holding.status_code} {holding.text}"
                )
                owned_local_holdings[actor] = holding.json()["data"]["holding_id"]

    owned_local_watchlists: dict[str, str] = {}
    if path.startswith("/api/v1/local-watchlists/{watchlist_id}"):
        for actor in ("user_a", "user_b"):
            created = local_client.post(
                "/api/v1/local-watchlists",
                json={"name": f"Matrix {actor}"},
                headers=actor_headers[actor],
            )
            assert created.status_code == status.HTTP_201_CREATED, (
                f"Could not seed {actor}'s local watchlist: {created.status_code} {created.text}"
            )
            owned_local_watchlists[actor] = created.json()["data"]["watchlist_id"]

    expected_success = _success_status(operation)
    expected_public_errors = {
        ("POST", "/api/v1/auth/login"): {status.HTTP_401_UNAUTHORIZED},
        ("POST", "/api/v1/auth/refresh"): {
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        },
        ("POST", "/api/v1/auth/google/callback"): {
            status.HTTP_401_UNAUTHORIZED,
        },
        ("POST", "/api/v1/onboarding-contract/profile"): {
            status.HTTP_400_BAD_REQUEST,
        },
        ("POST", "/api/v1/onboarding-contract/complete"): {
            status.HTTP_400_BAD_REQUEST,
        },
        ("GET", "/api/v1/demo/error"): {status.HTTP_400_BAD_REQUEST},
        ("GET", "/api/v1/demo/error500"): {status.HTTP_500_INTERNAL_SERVER_ERROR},
    }

    if path == "/api/v1/local-paper/account/ledger":
        for actor in ("user_a", "user_b"):
            open_response = route_client.post(
                "/api/v1/local-paper/account/open",
                json={
                    "foundation_version": "market_foundation.v1",
                    "currency": "USD",
                },
                headers=actor_headers[actor],
            )
            assert open_response.status_code == status.HTTP_200_OK, (
                f"Could not seed {actor}'s local paper ledger: "
                f"{open_response.status_code} {open_response.text}"
            )

    fraud_analysis_ids: dict[str, str] = {}
    fraud_feedback_ids: dict[str, str] = {}
    fraud_feedback_reads = {
        ("GET", "/api/v1/fraud/feedback"),
        ("GET", "/api/v1/fraud/feedback/{feedback_id}"),
    }
    if (method, path) == ("POST", "/api/v1/fraud/feedback") or (
        method,
        path,
    ) in fraud_feedback_reads:
        for fraud_actor in ("user_a", "user_b", "admin"):
            analysis_response = route_client.post(
                "/api/v1/fraud/analyze",
                json={"message": "Your account is secure. No action is required."},
                headers=actor_headers[fraud_actor],
            )
            assert analysis_response.status_code == status.HTTP_201_CREATED, (
                f"Could not seed {fraud_actor}'s fraud analysis: "
                f"{analysis_response.status_code} {analysis_response.text}"
            )
            analysis_id = analysis_response.json()["data"].get("analysis_id")
            assert isinstance(analysis_id, str) and analysis_id
            fraud_analysis_ids[fraud_actor] = analysis_id
            if (method, path) in fraud_feedback_reads:
                feedback_response = route_client.post(
                    "/api/v1/fraud/feedback",
                    json={
                        "analysis_id": analysis_id,
                        "feedback_category": "FALSE_ALARM",
                    },
                    headers=actor_headers[fraud_actor],
                )
                assert feedback_response.status_code == status.HTTP_201_CREATED, (
                    f"Could not seed {fraud_actor}'s fraud feedback: "
                    f"{feedback_response.status_code} {feedback_response.text}"
                )
                feedback_id = feedback_response.json()["data"].get("feedback_id")
                assert isinstance(feedback_id, str) and feedback_id
                fraud_feedback_ids[fraud_actor] = feedback_id

    for actor in ("anonymous", "user_a", "user_b", "admin"):
        headers = None if actor == "anonymous" else actor_headers[actor]
        # A generic JWT is deliberately not a local-app session and is denied there.
        local_admin = (
            actor == "admin"
            and path.startswith("/api/v1/local-")
            and path != "/api/v1/local-auth/mock-login"
        )
        kwargs = _request_arguments(method, path, operation, openapi, actor)
        actor_request_path = request_path
        if actor in owned_watchlists:
            actor_request_path = actor_request_path.replace(
                "c0b8947b-8cec-4db4-b743-8d16dbf105b0",
                owned_watchlists[actor],
            )
        if actor in owned_local_portfolios:
            actor_request_path = actor_request_path.replace(
                "ba8f1b1f-e715-45bc-9d26-e219c2a2eb94",
                owned_local_portfolios[actor],
            )
            if actor in owned_local_holdings:
                actor_request_path = actor_request_path.replace(
                    "45c9ad29-e83f-4aa9-93cf-5e76e71f814c",
                    owned_local_holdings[actor],
                )
        if actor in owned_local_watchlists:
            actor_request_path = actor_request_path.replace(
                "c0b8947b-8cec-4db4-b743-8d16dbf105b0",
                owned_local_watchlists[actor],
            )
        if actor in fraud_feedback_ids and path == "/api/v1/fraud/feedback/{feedback_id}":
            actor_request_path = f"/api/v1/fraud/feedback/{fraud_feedback_ids[actor]}"
        if actor in fraud_analysis_ids and (method, path) == (
            "POST",
            "/api/v1/fraud/feedback",
        ):
            kwargs["json"] = {
                "analysis_id": fraud_analysis_ids[actor],
                "feedback_category": "FALSE_ALARM",
            }
        response = route_client.request(
            method,
            actor_request_path,
            headers=headers,
            **kwargs,
        )

        if access == "admin" and actor != "admin":
            expected_denial = (
                status.HTTP_401_UNAUTHORIZED if actor == "anonymous" else status.HTTP_403_FORBIDDEN
            )
            assert response.status_code == expected_denial, (
                f"{actor} must be forbidden from admin route {method} {path}; "
                f"got {response.status_code}: {response.text}"
            )
            continue
        if access == "user" and actor == "anonymous":
            assert response.status_code in {
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            }, f"Anonymous access to {method} {path} was not rejected: {response.status_code}"
            continue
        if local_admin:
            assert response.status_code == status.HTTP_401_UNAUTHORIZED, (
                "The JWT admin identity must not authenticate as a local-app session: "
                f"{response.status_code} {response.text}"
            )
            continue
        if access == "public":
            special_errors = expected_public_errors.get((method, path))
            if special_errors:
                assert response.status_code in special_errors, (
                    f"Unexpected public-route result for {method} {path} as {actor}: "
                    f"{response.status_code} {response.text}"
                )
            else:
                assert response.status_code == expected_success, (
                    f"Public route {method} {path} did not return its documented success "
                    f"for {actor}: {response.status_code} {response.text}"
                )
            continue

        if access == "admin":
            assert response.status_code == expected_success, (
                f"Admin operation {method} {path} failed for admin: "
                f"{response.status_code} {response.text}"
            )
            if path.endswith("/toggle"):
                assert response.json().get("success") is True
                assert response.json()["data"]["enabled"] is True
                flags_response = paper_matrix_dependencies.get(
                    "/api/v1/ops/flags", headers=_auth(token_admin)
                )
                assert flags_response.status_code == status.HTTP_200_OK
                flags = flags_response.json()["data"]
                assert (
                    next(flag for flag in flags if flag["flag_key"] == "FEATURE_AI_ASSISTANT")[
                        "enabled"
                    ]
                    is True
                )
            else:
                signer = response.json()["stakeholder_name"]
                signoffs = paper_matrix_dependencies.get(
                    "/api/v1/release/uat-signoffs", headers=_auth(token_admin)
                )
                assert signoffs.status_code == status.HTTP_200_OK
                assert any(item["stakeholder_name"] == signer for item in signoffs.json())
            continue

        seeded_resource = (
            path.startswith("/api/v1/watchlists/{watchlist_id}")
            or path.startswith("/api/v1/local-portfolios/{portfolio_id}")
            or path.startswith("/api/v1/local-watchlists/{watchlist_id}")
            or path == "/api/v1/fraud/feedback/{feedback_id}"
        )
        expected = (
            {expected_success}
            if seeded_resource or "{" not in path
            else {status.HTTP_404_NOT_FOUND}
        )
        assert response.status_code in expected, (
            f"Authenticated {actor} could not perform the expected operation "
            f"{method} {path}; expected {sorted(expected)}, got "
            f"{response.status_code}: {response.text}"
        )
        if (method, path) == ("POST", "/api/v1/fraud/analyze"):
            assert response.json()["data"].get("analysis_id")
        elif (method, path) == ("POST", "/api/v1/fraud/feedback"):
            data = response.json()["data"]
            assert data["analysis_id"] == fraud_analysis_ids[actor]
            assert data["user_id"] == str(
                {"user_a": USER_A_ID, "user_b": USER_B_ID, "admin": ADMIN_ID}[actor]
            )
            if actor == "user_b":
                cross_user_feedback = route_client.post(
                    "/api/v1/fraud/feedback",
                    json={
                        "analysis_id": fraud_analysis_ids["user_a"],
                        "feedback_category": "FALSE_ALARM",
                    },
                    headers=actor_headers["user_b"],
                )
                assert cross_user_feedback.status_code == status.HTTP_404_NOT_FOUND
        elif (method, path) == ("GET", "/api/v1/fraud/feedback"):
            listed_ids = {item["feedback_id"] for item in response.json()["data"]}
            assert fraud_feedback_ids[actor] in listed_ids
            if actor == "user_b":
                assert fraud_feedback_ids["user_a"] not in listed_ids
        elif (method, path) == ("GET", "/api/v1/fraud/feedback/{feedback_id}"):
            assert response.json()["data"]["feedback_id"] == fraud_feedback_ids[actor]
            if actor == "user_b":
                cross_user_feedback = route_client.get(
                    f"/api/v1/fraud/feedback/{fraud_feedback_ids['user_a']}",
                    headers=actor_headers["user_b"],
                )
                assert cross_user_feedback.status_code == status.HTTP_404_NOT_FOUND


def test_news_public_routes_return_identical_200_data_across_all_actors(
    token_a: str,
    token_b: str,
    token_admin: str,
    paper_matrix_dependencies: TestClient,
) -> None:
    """Public S6-PA01 news endpoints must return HTTP 200 and identical data for all actors."""
    actor_headers: dict[str, dict[str, str]] = {
        "anonymous": {},
        "user_a": _auth(token_a),
        "user_b": _auth(token_b),
        "admin": _auth(token_admin),
    }
    for url in ("/api/v1/news", "/api/v1/news/tickers/AAPL/sentiment"):
        payloads: dict[str, Any] = {}
        for actor, headers in actor_headers.items():
            response = paper_matrix_dependencies.get(url, headers=headers)
            assert response.status_code == status.HTTP_200_OK, (
                f"{url} returned {response.status_code} for {actor}: {response.text}"
            )
            payloads[actor] = response.json()["data"]
        baseline = payloads["anonymous"]
        assert len(baseline["items"]) == 1
        assert all(payload == baseline for payload in payloads.values())
