from fastapi.testclient import TestClient

from app.auth.principal import Principal, get_current_principal
from app.main import create_app
from app.services import learning_service


def make_client(user_id: str) -> TestClient:
    learning_service.reset_stores()
    app = create_app()
    app.dependency_overrides[get_current_principal] = lambda: Principal(user_id=user_id)
    return TestClient(app)


def test_learning_api_does_not_expose_quiz_answer_key() -> None:
    client = make_client("api-user")
    response = client.get("/api/v1/learning/quizzes/needs-wants-quiz")

    assert response.status_code == 200
    payload = response.json()
    serialized = str(payload)
    assert "correct_option_id" not in serialized
    assert "passing_score" not in serialized


def test_learning_api_submit_attempt_progress_and_isolation() -> None:
    user_a = make_client("api-a")
    submitted = user_a.post(
        "/api/v1/learning/quizzes/needs-wants-quiz/attempts",
        json={"answers": [{"question_id": "nw-1", "selected_option_id": "a"}]},
    )
    assert submitted.status_code == 200
    assert submitted.json()["data"]["score"] == 100

    progress_a = user_a.get("/api/v1/learning/progress")
    assert progress_a.status_code == 200
    assert progress_a.json()["data"]["attempt_count"] == 1

    user_b = make_client("api-b")
    progress_b = user_b.get("/api/v1/learning/progress")
    assert progress_b.status_code == 200
    assert progress_b.json()["data"]["attempt_count"] == 0


def test_learning_api_returns_not_found_for_unknown_resources() -> None:
    client = make_client("api-user")

    assert client.get("/api/v1/learning/modules/not-real").status_code == 404
    assert client.get("/api/v1/learning/lessons/not-real").status_code == 404
    assert client.get("/api/v1/learning/quizzes/not-real").status_code == 404
