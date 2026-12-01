"""FastAPI integration/contract tests for S5-MR02 learning API endpoints."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import create_app
from app.repositories.learning_repository import LearningRepository
from app.routers import privacy as privacy_router
from app.services import learning_service


def _auth(user_id: str) -> dict[str, str]:
    token = create_access_token({"sub": user_id, "user_id": user_id})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def learning_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "api_test.sqlite3"
    settings = Settings(app_persistence="sqlite", local_db_path=db_path)
    repo = LearningRepository(db_path)
    repo.settings = settings
    monkeypatch.setattr(learning_service, "learning_repository", repo)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------------------
# Auth guard
# ---------------------------------------------------------------------------


def test_learning_endpoints_require_auth(learning_client: TestClient) -> None:
    for method, path in [
        ("GET", "/api/v1/learning/modules"),
        ("GET", "/api/v1/learning/modules/budgeting-basics"),
        ("GET", "/api/v1/learning/lessons"),
        ("GET", "/api/v1/learning/quizzes/needs-wants-quiz"),
        ("GET", "/api/v1/learning/progress"),
    ]:
        resp = learning_client.request(method, path)
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Module and lesson catalogue
# ---------------------------------------------------------------------------


def test_list_modules_returns_envelope(learning_client: TestClient) -> None:
    resp = learning_client.get("/api/v1/learning/modules", headers=_auth("u1"))
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert isinstance(data["data"], list)
    assert len(data["data"]) >= 1
    budgeting = next(module for module in data["data"] if module["module_id"] == "budgeting-basics")
    needs_wants = next(
        lesson for lesson in budgeting["lessons"] if lesson["lesson_id"] == "needs-wants"
    )
    assert needs_wants["quiz_id"] == "needs-wants-quiz"


def test_authored_learning_content_is_served_with_attribution(
    learning_client: TestClient,
) -> None:
    headers = _auth("u1")
    module_response = learning_client.get(
        "/api/v1/learning/modules/investing-foundations", headers=headers
    )
    assert module_response.status_code == 200
    module = module_response.json()["data"]
    assert module["source"]
    assert module["licence"]
    assert len(module["lessons"]) == 3
    assert all(lesson["source"] and lesson["licence"] for lesson in module["lessons"])

    lesson_response = learning_client.get(
        "/api/v1/learning/lessons/investing-foundations-investing-involves-risk",
        headers=headers,
    )
    assert lesson_response.status_code == 200
    lesson = lesson_response.json()["data"]
    assert "Investments may lose value." in lesson["content"]
    assert lesson["source"]
    assert lesson["licence"]

    quiz_response = learning_client.get(
        "/api/v1/learning/quizzes/investing-foundations-quiz", headers=headers
    )
    assert quiz_response.status_code == 200
    quiz = quiz_response.json()["data"]
    assert quiz["source"]
    assert quiz["licence"]
    assert len(quiz["questions"]) == 3
    for question in quiz["questions"]:
        assert question["source"]
        assert question["licence"]
        assert "correct_option_id" not in question


def test_get_module_404_for_unknown(learning_client: TestClient) -> None:
    resp = learning_client.get("/api/v1/learning/modules/no-such-module", headers=_auth("u1"))
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Quiz answer-key omission
# ---------------------------------------------------------------------------


def test_get_quiz_omits_correct_answer_before_submission(learning_client: TestClient) -> None:
    resp = learning_client.get("/api/v1/learning/quizzes/needs-wants-quiz", headers=_auth("u1"))
    assert resp.status_code == 200
    quiz = resp.json()["data"]
    assert "passing_score" not in quiz
    for question in quiz["questions"]:
        assert "correct_option_id" not in question


# ---------------------------------------------------------------------------
# Quiz attempt submission and read-back
# ---------------------------------------------------------------------------


def test_submit_quiz_and_read_back_attempt(learning_client: TestClient) -> None:
    resp = learning_client.post(
        "/api/v1/learning/quizzes/needs-wants-quiz/submit",
        headers=_auth("u2"),
        json={"answers": [{"question_id": "nw-1", "selected_option_id": "a"}]},
    )
    assert resp.status_code == 200
    result = resp.json()["data"]
    assert result["score"] == 100
    assert result["passed"] is True
    attempt_id = result["attempt_id"]

    # Read the attempt back via GET /attempts/{attempt_id}
    get_resp = learning_client.get(f"/api/v1/learning/attempts/{attempt_id}", headers=_auth("u2"))
    assert get_resp.status_code == 200
    assert get_resp.json()["data"]["attempt_id"] == attempt_id


# ---------------------------------------------------------------------------
# User progress isolation
# ---------------------------------------------------------------------------


def test_progress_is_isolated_per_user(learning_client: TestClient) -> None:
    # user-a submits quiz
    learning_client.post(
        "/api/v1/learning/quizzes/needs-wants-quiz/submit",
        headers=_auth("iso-a"),
        json={"answers": [{"question_id": "nw-1", "selected_option_id": "a"}]},
    )
    # user-b sees zero attempts
    resp = learning_client.get("/api/v1/learning/progress", headers=_auth("iso-b"))
    assert resp.status_code == 200
    assert resp.json()["data"]["attempt_count"] == 0


# ---------------------------------------------------------------------------
# 404 for non-existent resources
# ---------------------------------------------------------------------------


def test_get_unknown_quiz_returns_404(learning_client: TestClient) -> None:
    resp = learning_client.get("/api/v1/learning/quizzes/bogus-quiz", headers=_auth("u1"))
    assert resp.status_code == 404


def test_get_unknown_attempt_returns_404(learning_client: TestClient) -> None:
    resp = learning_client.get(
        "/api/v1/learning/attempts/00000000-0000-0000-0000-000000000000", headers=_auth("u1")
    )
    assert resp.status_code == 404


def test_privacy_export_download_contains_learning_data(
    learning_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LearningRepository(tmp_path / "privacy_export.sqlite3")
    repo.settings = Settings(app_persistence="sqlite", local_db_path=repo.db_path)
    monkeypatch.setattr(privacy_router, "learning_repository", repo)
    repo.mark_lesson_complete("privacy-user", "needs-wants")
    repo.save_attempt(
        {
            "attempt_id": "attempt-export-1",
            "user_id": "privacy-user",
            "quiz_id": "needs-wants-quiz",
            "score": 100,
            "total_questions": 1,
            "correct_answers": 1,
            "passed": True,
            "results": [
                {
                    "question_id": "nw-1",
                    "selected_option_id": "a",
                    "correct_option_id": "a",
                    "is_correct": True,
                }
            ],
            "submitted_at": "2026-11-29T00:00:00Z",
        }
    )

    action = learning_client.post(
        "/api/v1/privacy/action",
        headers=_auth("privacy-user"),
        json={"action": "EXPORT", "confirm_explicit": True},
    )
    assert action.status_code == 200
    download_url = action.json()["data"]["download_url"]
    bundle = learning_client.get(download_url, headers=_auth("privacy-user"))
    assert bundle.status_code == 200
    assert "attachment" in bundle.headers["content-disposition"]
    assert bundle.json()["learning"] == {
        "completed_lesson_ids": ["needs-wants"],
        "quiz_attempts": [
            {
                "attempt_id": "attempt-export-1",
                "user_id": "privacy-user",
                "quiz_id": "needs-wants-quiz",
                "score": 100,
                "total_questions": 1,
                "correct_answers": 1,
                "passed": True,
                "results": [
                    {
                        "question_id": "nw-1",
                        "selected_option_id": "a",
                        "correct_option_id": "a",
                        "is_correct": True,
                    }
                ],
                "submitted_at": "2026-11-29T00:00:00Z",
            }
        ],
    }


def test_privacy_export_download_is_user_scoped(learning_client: TestClient) -> None:
    action = learning_client.post(
        "/api/v1/privacy/action",
        headers=_auth("export-owner"),
        json={"action": "EXPORT", "confirm_explicit": True},
    )
    download_url = action.json()["data"]["download_url"]
    response = learning_client.get(download_url, headers=_auth("another-user"))
    assert response.status_code == 404
