from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.principal import Principal, get_current_principal
from app.repositories.fraud_repository import FraudRepositoryError
from app.routers.fraud import router
from app.schemas.scam import ScamAnalysisResponse


class FakeFraudRepository:
    def __init__(self) -> None:
        self.checks: dict[tuple[str, str], ScamAnalysisResponse] = {}
        self.feedback: dict[tuple[str, str], dict[str, Any]] = {}
        self.fail_on: set[str] = set()

    def _raise_if_configured(self, operation: str) -> None:
        if operation in self.fail_on:
            raise FraudRepositoryError("simulated persistence failure")

    def save_check(self, user_id: str, analysis: ScamAnalysisResponse) -> None:
        self._raise_if_configured("save_check")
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
        self._raise_if_configured("submit_feedback")
        if (user_id, check_id) not in self.checks:
            return None
        row = {
            "feedback_id": feedback_id,
            "analysis_id": check_id,
            "user_id": user_id,
            "feedback_category": feedback_label,
            "user_comments": notes,
            "created_at": "2026-11-30T12:00:00+00:00",
            "status": "SUBMITTED",
        }
        self.feedback[(user_id, feedback_id)] = row
        return row

    def get_feedback(self, *, user_id: str, feedback_id: str) -> dict[str, Any] | None:
        self._raise_if_configured("get_feedback")
        return self.feedback.get((user_id, feedback_id))

    def list_feedback(self, *, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        self._raise_if_configured("list_feedback")
        return [row for (owner, _), row in self.feedback.items() if owner == user_id][:limit]


@pytest.fixture
def api() -> Iterator[tuple[TestClient, FakeFraudRepository]]:
    repository = FakeFraudRepository()
    application = FastAPI()
    application.include_router(router)
    application.dependency_overrides[get_current_principal] = lambda: Principal(
        user_id="user-alice"
    )
    import app.routers.fraud as fraud_module

    original_repository = fraud_module.fraud_repository
    fraud_module.fraud_repository = repository  # type: ignore[assignment]
    try:
        with TestClient(application) as client:
            yield client, repository
    finally:
        fraud_module.fraud_repository = original_repository


def test_analyze_returns_success_envelope_and_persists_redacted_text(api):
    client, repository = api
    raw_message = "URGENT: share OTP 827364 or call +91 9812345670 to unblock your account."

    response = client.post("/api/v1/fraud/analyze", json={"message": raw_message})

    assert response.status_code == 201
    body = response.json()
    assert body["success"] is True
    data = body["data"]
    assert "[REDACTED_OTP_PIN]" in data["redaction"]["redacted_text"]
    assert "[REDACTED_PHONE]" in data["redaction"]["redacted_text"]
    assert "827364" not in data["redaction"]["redacted_text"]
    assert "9812345670" not in data["redaction"]["redacted_text"]
    key = ("user-alice", data["analysis_id"])
    assert key in repository.checks
    stored = repository.checks[key].redaction.redacted_text
    assert "827364" not in stored
    assert "9812345670" not in stored


def test_feedback_redacts_notes_and_is_scoped_to_authenticated_user(api):
    client, repository = api
    analysis = client.post(
        "/api/v1/fraud/analyze",
        json={"message": "Your account is now safe."},
    ).json()["data"]
    response = client.post(
        "/api/v1/fraud/feedback",
        json={
            "analysis_id": analysis["analysis_id"],
            "feedback_category": "FALSE_ALARM",
            "user_comments": "Call me at 9812345670; OTP 456789.",
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["user_id"] == "user-alice"
    assert "[REDACTED_PHONE]" in data["user_comments"]
    assert "[REDACTED_OTP_PIN]" in data["user_comments"]
    assert "9812345670" not in data["user_comments"]
    assert "456789" not in data["user_comments"]
    assert ("user-alice", data["feedback_id"]) in repository.feedback


def test_feedback_for_another_users_check_is_not_created(api):
    client, repository = api
    repository.checks[("user-bob", "bob-check")] = ScamAnalysisResponse.model_construct()
    response = client.post(
        "/api/v1/fraud/feedback",
        json={
            "analysis_id": "bob-check",
            "feedback_category": "FALSE_ALARM",
            "user_comments": None,
        },
    )

    assert response.status_code == 404
    assert repository.feedback == {}


def test_feedback_reads_do_not_disclose_other_users_records(api):
    client, repository = api
    repository.feedback[("user-bob", "fb-bob")] = {
        "feedback_id": "fb-bob",
        "analysis_id": "bob-check",
        "user_id": "user-bob",
        "feedback_category": "FALSE_ALARM",
        "user_comments": None,
        "created_at": "2026-11-30T12:00:00+00:00",
        "status": "SUBMITTED",
    }

    assert client.get("/api/v1/fraud/feedback/fb-bob").status_code == 404
    listed = client.get("/api/v1/fraud/feedback").json()["data"]
    assert listed == []


def test_fraud_routes_require_authentication() -> None:
    application = FastAPI()
    application.include_router(router)
    with TestClient(application) as unauthenticated_client:
        response = unauthenticated_client.get("/api/v1/fraud/feedback")
    assert response.status_code == 401


@pytest.mark.parametrize("message", ["", "x" * 5001])
def test_analyze_rejects_empty_and_overlong_messages(api, message: str) -> None:
    client, _ = api
    response = client.post("/api/v1/fraud/analyze", json={"message": message})
    assert response.status_code == 422


def test_analyze_converts_analyzer_exception_to_safe_503(api, monkeypatch) -> None:
    client, _ = api
    import app.routers.fraud as fraud_module

    def fail_analysis(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("sensitive internal classifier details")

    monkeypatch.setattr(fraud_module.scam_service, "analyze_message", fail_analysis)
    response = client.post("/api/v1/fraud/analyze", json={"message": "Check your account"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Fraud analysis is temporarily unavailable."
    assert "sensitive internal classifier details" not in response.text


def test_analysis_repository_failure_returns_503(api) -> None:
    client, repository = api
    repository.fail_on.add("save_check")
    response = client.post("/api/v1/fraud/analyze", json={"message": "Check your account"})
    assert response.status_code == 503


def test_feedback_rejects_unknown_and_overlong_categories(api) -> None:
    client, _ = api
    for category in ("NOT_A_CATEGORY", "X" * 41):
        response = client.post(
            "/api/v1/fraud/feedback",
            json={
                "analysis_id": "missing-check",
                "feedback_category": category,
                "user_comments": None,
            },
        )
        assert response.status_code == 422


def test_feedback_repository_failure_returns_503(api) -> None:
    client, repository = api
    repository.fail_on.add("submit_feedback")
    response = client.post(
        "/api/v1/fraud/feedback",
        json={
            "analysis_id": "some-check",
            "feedback_category": "FALSE_ALARM",
            "user_comments": None,
        },
    )
    assert response.status_code == 503


@pytest.mark.parametrize(
    "operation,method,path",
    [
        ("list_feedback", "get", "/api/v1/fraud/feedback"),
        ("get_feedback", "get", "/api/v1/fraud/feedback/fb-missing"),
    ],
)
def test_feedback_read_repository_failures_return_503(api, operation, method, path) -> None:
    client, repository = api
    repository.fail_on.add(operation)
    response = getattr(client, method)(path)
    assert response.status_code == 503


def test_feedback_list_rejects_out_of_range_limit(api) -> None:
    client, _ = api
    assert client.get("/api/v1/fraud/feedback?limit=0").status_code == 422


def test_feedback_get_returns_404_for_unknown_feedback(api) -> None:
    client, _ = api
    assert client.get("/api/v1/fraud/feedback/fb-missing").status_code == 404

