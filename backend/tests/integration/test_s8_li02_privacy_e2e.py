"""End-to-end privacy export and erasure contract for S8-LI02."""

import sqlite3

from fastapi.testclient import TestClient

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import create_app
from app.repositories.learning_repository import LearningRepository
from app.routers import privacy as privacy_router
from app.services.privacy_registry import PrivacyRegistry


def _headers(user_id: str) -> dict[str, str]:
    token = create_access_token({"sub": user_id, "user_id": user_id, "roles": ["user"]})
    return {"Authorization": f"Bearer {token}"}


def test_export_download_delete_preserves_other_users_data(tmp_path, monkeypatch):
    db_path = tmp_path / "s8_li02.sqlite3"
    settings = Settings(app_persistence="sqlite", local_db_path=db_path)
    registry = PrivacyRegistry()
    registry.settings = settings
    learning = LearningRepository(db_path)
    learning.settings = settings
    monkeypatch.setattr(privacy_router, "privacy_registry", registry)
    monkeypatch.setattr(privacy_router, "learning_repository", learning)

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "CREATE TABLE users (user_id TEXT PRIMARY KEY, email TEXT, password_hash TEXT)"
        )
        connection.execute(
            "CREATE TABLE goals (user_id TEXT NOT NULL, goal_id TEXT NOT NULL, title TEXT)"
        )
        connection.executemany(
            "INSERT INTO users VALUES (?, ?, ?)",
            [
                ("owner", "owner@example.test", "owner-secret-hash"),
                ("other", "other@example.test", "other-secret-hash"),
            ],
        )
        connection.executemany(
            "INSERT INTO goals VALUES (?, ?, ?)",
            [("owner", "goal-owner", "Emergency fund"), ("other", "goal-other", "Travel")],
        )

    learning.mark_lesson_complete("owner", "needs-wants")
    learning.mark_lesson_complete("other", "needs-wants")

    with TestClient(create_app(settings)) as client:
        owner_headers = _headers("owner")
        other_headers = _headers("other")
        action = client.post(
            "/api/v1/privacy/action",
            headers=owner_headers,
            json={"action": "EXPORT", "confirm_explicit": True},
        )
        assert action.status_code == 200
        action_data = action.json()["data"]
        assert action_data["action"] == "EXPORT"
        assert action_data["status"] == "COMPLETED"

        download_url = action_data["download_url"]
        bundle_response = client.get(download_url, headers=owner_headers)
        assert bundle_response.status_code == 200
        assert "attachment" in bundle_response.headers["content-disposition"]
        bundle = bundle_response.json()
        assert bundle["data"]["goals"] == [
            {"user_id": "owner", "goal_id": "goal-owner", "title": "Emergency fund"}
        ]
        assert bundle["learning"]["completed_lesson_ids"] == ["needs-wants"]
        assert "password_hash" not in bundle["data"]["users"][0]
        assert client.get(download_url, headers=other_headers).status_code == 404

        delete = client.post(
            "/api/v1/privacy/action",
            headers=owner_headers,
            json={"action": "DELETE", "confirm_explicit": True},
        )
        assert delete.status_code == 200
        assert delete.json()["data"]["status"] == "COMPLETED"
        assert client.get(download_url, headers=owner_headers).status_code == 404

    assert registry.export_user_data("owner") == {}
    assert learning.export_user_data("owner") == {
        "completed_lesson_ids": [],
        "quiz_attempts": [],
    }
    assert registry.export_user_data("other")["goals"] == [
        {"user_id": "other", "goal_id": "goal-other", "title": "Travel"}
    ]
    assert learning.export_user_data("other")["completed_lesson_ids"] == ["needs-wants"]
