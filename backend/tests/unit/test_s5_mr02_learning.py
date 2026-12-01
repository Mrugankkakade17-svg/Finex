"""Unit tests for S5-MR02 learning service (answer-key, scoring, isolation, persistence)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.repositories.learning_repository import LearningRepository
from app.services import learning_service

# ---------------------------------------------------------------------------
# Fixtures: swap in a fresh SQLite-backed repo per test
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every test its own empty SQLite-backed LearningRepository."""
    repo = LearningRepository(tmp_path / "learning_test.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)


# ---------------------------------------------------------------------------
# Answer-key protection
# ---------------------------------------------------------------------------


def test_get_quiz_omits_correct_option_and_passing_score() -> None:
    quiz = learning_service.get_quiz("needs-wants-quiz")
    assert quiz is not None
    assert "passing_score" not in quiz
    for question in quiz["questions"]:
        assert "correct_option_id" not in question


# ---------------------------------------------------------------------------
# Submission scoring + answer-key reveal
# ---------------------------------------------------------------------------


def test_submit_quiz_correct_answer_scores_100_and_passes() -> None:
    result = learning_service.submit_quiz(
        "user-a",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )
    assert result["score"] == 100
    assert result["passed"] is True
    assert result["results"][0]["is_correct"] is True
    assert result["results"][0]["correct_option_id"] == "a"


def test_submit_quiz_wrong_answer_scores_0_and_fails() -> None:
    result = learning_service.submit_quiz(
        "user-a",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "b"}],
    )
    assert result["score"] == 0
    assert result["passed"] is False
    assert result["results"][0]["is_correct"] is False


# ---------------------------------------------------------------------------
# Validation guards
# ---------------------------------------------------------------------------


def test_submit_quiz_missing_question_raises_400() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        learning_service.submit_quiz("user-a", "needs-wants-quiz", [])
    assert exc_info.value.status_code == 400


def test_submit_quiz_unknown_question_raises_400() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        learning_service.submit_quiz(
            "user-a",
            "needs-wants-quiz",
            [{"question_id": "BOGUS", "selected_option_id": "a"}],
        )
    assert exc_info.value.status_code == 400


def test_submit_quiz_invalid_option_raises_400() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        learning_service.submit_quiz(
            "user-a",
            "needs-wants-quiz",
            [{"question_id": "nw-1", "selected_option_id": "z"}],
        )
    assert exc_info.value.status_code == 400


def test_submit_quiz_duplicate_question_raises_400() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        learning_service.submit_quiz(
            "user-a",
            "needs-wants-quiz",
            [
                {"question_id": "nw-1", "selected_option_id": "a"},
                {"question_id": "nw-1", "selected_option_id": "b"},
            ],
        )
    assert exc_info.value.status_code == 400


# ---------------------------------------------------------------------------
# Persistence: attempts survive beyond the original call
# ---------------------------------------------------------------------------


def test_attempt_is_readable_after_submission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Attempt persisted to SQLite and read back by attempt_id."""
    repo = LearningRepository(tmp_path / "persist_test.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)

    result = learning_service.submit_quiz(
        "user-persist",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )
    attempt_id = result["attempt_id"]

    # Read back through repo directly (simulates server restart with same DB)
    repo2 = LearningRepository(tmp_path / "persist_test.sqlite3")
    fetched = repo2.get_attempt("user-persist", attempt_id)
    assert fetched is not None
    assert fetched["score"] == 100
    assert fetched["passed"] is True
    assert fetched["quiz_id"] == "needs-wants-quiz"


def test_lesson_completion_survives_repo_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LearningRepository(tmp_path / "lesson_persist.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)

    learning_service.mark_lesson_complete("user-p", "needs-wants")

    repo2 = LearningRepository(tmp_path / "lesson_persist.sqlite3")
    assert "needs-wants" in repo2.get_completed_lessons("user-p")


# ---------------------------------------------------------------------------
# Cross-user isolation
# ---------------------------------------------------------------------------


def test_user_cannot_see_other_users_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LearningRepository(tmp_path / "iso_test.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)

    learning_service.submit_quiz(
        "user-a",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )
    # user-b has no attempts
    assert learning_service.get_progress("user-b")["attempt_count"] == 0
    assert repo.list_attempts_for_user("user-b") == []


def test_user_cannot_see_other_users_lesson_completions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LearningRepository(tmp_path / "iso_lessons.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)

    learning_service.mark_lesson_complete("user-a", "needs-wants")
    assert "needs-wants" not in repo.get_completed_lessons("user-b")


# ---------------------------------------------------------------------------
# Privacy: export and deletion
# ---------------------------------------------------------------------------


def test_privacy_export_includes_learning_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LearningRepository(tmp_path / "priv_export.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)

    learning_service.mark_lesson_complete("user-priv", "needs-wants")
    learning_service.submit_quiz(
        "user-priv",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )

    export = repo.export_user_data("user-priv")
    assert "needs-wants" in export["completed_lesson_ids"]
    assert len(export["quiz_attempts"]) == 1


def test_privacy_deletion_removes_all_learning_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LearningRepository(tmp_path / "priv_delete.sqlite3")
    monkeypatch.setattr(learning_service, "learning_repository", repo)

    learning_service.mark_lesson_complete("user-del", "needs-wants")
    learning_service.submit_quiz(
        "user-del",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )

    repo.delete_user_data("user-del")
    assert repo.get_completed_lessons("user-del") == set()
    assert repo.list_attempts_for_user("user-del") == []
