import pytest

from app.services import learning_service


def setup_function() -> None:
    learning_service.reset_stores()


def test_quiz_answer_key_is_not_exposed_before_submission() -> None:
    quiz = learning_service.get_quiz("needs-wants-quiz")

    assert quiz is not None
    serialized = str(quiz)
    assert "correct_option_id" not in serialized
    assert "passing_score" not in serialized


def test_quiz_submission_scores_and_returns_only_after_submission() -> None:
    attempt = learning_service.submit_quiz(
        "user-a",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )

    assert attempt["score"] == 100
    assert attempt["passed"] is True
    assert attempt["correct_answers"] == 1
    assert attempt["results"][0]["correct_option_id"] == "a"


def test_quiz_rejects_missing_unknown_and_duplicate_answers() -> None:
    with pytest.raises(Exception, match="every question"):
        learning_service.submit_quiz("user-a", "needs-wants-quiz", [])

    with pytest.raises(Exception, match="Duplicate quiz answers"):
        learning_service.submit_quiz(
            "user-a",
            "needs-wants-quiz",
            [
                {"question_id": "nw-1", "selected_option_id": "a"},
                {"question_id": "nw-1", "selected_option_id": "b"},
            ],
        )

    with pytest.raises(Exception, match="Unknown quiz question"):
        learning_service.submit_quiz(
            "user-a",
            "needs-wants-quiz",
            [{"question_id": "unknown", "selected_option_id": "a"}],
        )


def test_progress_and_attempts_are_isolated_by_user() -> None:
    learning_service.mark_lesson_complete("user-a", "needs-wants")
    learning_service.submit_quiz(
        "user-a",
        "needs-wants-quiz",
        [{"question_id": "nw-1", "selected_option_id": "a"}],
    )

    progress_a = learning_service.get_progress("user-a")
    progress_b = learning_service.get_progress("user-b")

    assert progress_a["completed_lessons"] == 1
    assert progress_a["attempt_count"] == 1
    assert progress_b["completed_lessons"] == 0
    assert progress_b["attempt_count"] == 0


def test_invalid_option_is_rejected() -> None:
    with pytest.raises(Exception, match="Invalid quiz option"):
        learning_service.submit_quiz(
            "user-a",
            "needs-wants-quiz",
            [{"question_id": "nw-1", "selected_option_id": "wrong"}],
        )
