"""Persistence and API contracts for S7-PA02 alert preferences and events."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import create_app
from app.repositories.alert_repository import AlertRepository
from app.routers import alerts as alerts_router
from app.schemas.sprint6_ai_alerts import AlertRule, AlertRulePatch


def _rule(rule_id: str) -> AlertRule:
    return AlertRule(
        rule_id=rule_id,
        rule_name="AAPL threshold",
        condition_type="PRICE_THRESHOLD",
        target_symbol_or_goal="AAPL",
        comparison_operator="GT",
        threshold_value=200.0,
        cooldown_minutes=60,
        is_active=True,
        created_at="2026-01-01T00:00:00+00:00",
    )


def _headers(user_id: str) -> dict[str, str]:
    token = create_access_token({"sub": user_id, "user_id": user_id})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def alert_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, AlertRepository]]:
    database = tmp_path / "alerts.sqlite3"
    repository = AlertRepository(database)
    repository.settings = Settings(app_persistence="sqlite", local_db_path=database)
    monkeypatch.setattr(alerts_router, "alert_repository", repository)
    application = create_app(Settings(app_persistence="sqlite", local_db_path=database))
    with TestClient(application) as client:
        yield client, repository


def test_alert_rule_patch_is_partial_and_owner_scoped(
    alert_client: tuple[TestClient, AlertRepository],
) -> None:
    client, repository = alert_client
    repository.create_rule("user-a", _rule("rule-a"))

    updated = client.patch(
        "/api/v1/alerts/rules/rule-a",
        headers=_headers("user-a"),
        json={"rule_name": "Updated threshold", "is_active": False},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["rule_name"] == "Updated threshold"
    assert updated.json()["data"]["is_active"] is False
    assert updated.json()["data"]["threshold_value"] == 200.0

    cross_user = client.patch(
        "/api/v1/alerts/rules/rule-a",
        headers=_headers("user-b"),
        json={"threshold_value": 1.0},
    )
    assert cross_user.status_code == 404
    assert repository.list_rules("user-a")[0].threshold_value == 200.0

    assert (
        client.patch("/api/v1/alerts/rules/rule-a", headers=_headers("user-a"), json={}).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/alerts/rules/rule-a",
            headers=_headers("user-a"),
            json={"rule_name": None},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/alerts/rules/rule-a",
            headers=_headers("user-a"),
            json={"unexpected": True},
        ).status_code
        == 422
    )


def test_notification_preferences_default_patch_and_restart_are_user_scoped(
    alert_client: tuple[TestClient, AlertRepository],
) -> None:
    client, repository = alert_client
    initial = client.get("/api/v1/alerts/preferences", headers=_headers("user-a"))
    assert initial.status_code == 200
    assert initial.json()["data"]["in_app_enabled"] is True
    assert initial.json()["data"]["push_enabled"] is False

    updated = client.patch(
        "/api/v1/alerts/preferences",
        headers=_headers("user-a"),
        json={"push_enabled": True, "email_enabled": True},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["push_enabled"] is True
    assert updated.json()["data"]["email_enabled"] is True
    assert updated.json()["data"]["in_app_enabled"] is True

    restarted = AlertRepository(repository.db_path)
    restarted.settings = repository.settings
    assert restarted.get_preferences("user-a").push_enabled is True
    assert restarted.get_preferences("user-b").push_enabled is False
    assert (
        client.patch("/api/v1/alerts/preferences", headers=_headers("user-a"), json={}).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/v1/alerts/preferences",
            headers=_headers("user-a"),
            json={"unexpected": True},
        ).status_code
        == 422
    )


def test_alert_events_are_paginated_filtered_and_private_to_the_owner(
    alert_client: tuple[TestClient, AlertRepository],
) -> None:
    client, repository = alert_client
    repository.create_rule("user-a", _rule("rule-a"))
    repository.create_rule("user-b", _rule("rule-a"))
    with repository._sqlite_connection() as connection:
        with connection:
            connection.executemany(
                """
                INSERT INTO alert_events (
                    user_id, event_id, rule_id, dedupe_key, event_type, payload, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        "user-a",
                        "event-a1",
                        "rule-a",
                        "a-price-1",
                        "price",
                        json.dumps({"symbol": "AAPL", "price": 201.0}),
                        "2026-01-01T00:00:00+00:00",
                    ),
                    (
                        "user-a",
                        "event-a2",
                        "rule-a",
                        "a-price-2",
                        "price",
                        json.dumps({"symbol": "AAPL", "price": 202.0}),
                        "2026-01-02T00:00:00+00:00",
                    ),
                    (
                        "user-b",
                        "event-b1",
                        "rule-a",
                        "b-price-1",
                        "price",
                        json.dumps({"symbol": "MSFT", "price": 501.0}),
                        "2026-01-03T00:00:00+00:00",
                    ),
                ],
            )

    response = client.get(
        "/api/v1/alerts/events?limit=1&rule_id=rule-a", headers=_headers("user-a")
    )
    assert response.status_code == 200
    assert [event["event_id"] for event in response.json()["data"]] == ["event-a2"]
    assert response.json()["data"][0]["payload"]["price"] == 202.0

    other_user = client.get("/api/v1/alerts/events", headers=_headers("user-b"))
    assert [event["event_id"] for event in other_user.json()["data"]] == ["event-b1"]
    assert (
        client.get("/api/v1/alerts/events?limit=0", headers=_headers("user-a")).status_code == 422
    )


def test_new_events_create_deduplicated_persistent_notifications(
    alert_client: tuple[TestClient, AlertRepository],
) -> None:
    _client, repository = alert_client
    repository.create_rule("user-a", _rule("rule-a"))
    event = {
        "user_id": "user-a",
        "event_id": "event-a1",
        "rule_id": "rule-a",
        "dedupe_key": "price:AAPL:201",
        "event_type": "price",
        "payload": {
            "rule_name": "AAPL threshold",
            "target": "AAPL",
            "operator": "GT",
            "threshold": 200.0,
            "observed_value": 201.0,
        },
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }
    assert repository.persist_event_once(**event) is True
    assert repository.persist_event_once(**event) is False
    notifications = repository.list_notifications("user-a")
    notification = next(item for item in notifications if item.notification_id == "event-a1")
    assert notification.title == "AAPL threshold"
    assert "observed 201.0" in notification.body
    assert notification.is_read is False

    repository.update_preferences("user-a", {"in_app_enabled": False})
    disabled_event = {**event, "event_id": "event-a2", "dedupe_key": "price:AAPL:202"}
    assert repository.persist_event_once(**disabled_event) is True
    assert all(
        item.notification_id != "event-a2" for item in repository.list_notifications("user-a")
    )


def test_alert_rule_patch_schema_rejects_empty_and_null_payloads() -> None:
    with pytest.raises(ValidationError):
        AlertRulePatch.model_validate({})
    with pytest.raises(ValidationError):
        AlertRulePatch.model_validate({"cooldown_minutes": None})


def test_alert_rule_and_preference_routes_require_authentication(
    alert_client: tuple[TestClient, AlertRepository],
) -> None:
    client, _repository = alert_client
    responses = (
        client.get("/api/v1/alerts/preferences"),
        client.patch("/api/v1/alerts/preferences", json={"push_enabled": True}),
        client.get("/api/v1/alerts/events"),
        client.patch("/api/v1/alerts/rules/rule-a", json={"is_active": False}),
    )
    assert [response.status_code for response in responses] == [401, 401, 401, 401]
