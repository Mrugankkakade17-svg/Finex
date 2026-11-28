"""Authoritative local learning module, quiz attempt, and progress service."""

from __future__ import annotations

from datetime import datetime, timezone
from threading import RLock
from typing import Any
from uuid import uuid4

from fastapi import HTTPException


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


_lock = RLock()
_modules: dict[str, dict[str, Any]] = {}
_lesson_completion: dict[str, set[str]] = {}
_attempts: dict[str, list[dict[str, Any]]] = {}


def _seeded_content() -> None:
    if _modules:
        return
    _modules.update(
        {
            "budgeting-basics": {
                "module_id": "budgeting-basics",
                "title": "Budgeting Basics",
                "description": "Build a practical monthly spending plan.",
                "order": 1,
                "lessons": [
                    {
                        "lesson_id": "needs-wants",
                        "title": "Needs, Wants, and Goals",
                        "summary": "Separate essential spending from optional spending.",
                        "order": 1,
                        "estimated_minutes": 8,
                        "content": (
                            "Needs are essential expenses. Wants are optional choices. "
                            "Set goals so your plan has a clear purpose."
                        ),
                        "quiz_id": "needs-wants-quiz",
                    }
                ],
            },
            "privacy-and-safety": {
                "module_id": "privacy-and-safety",
                "title": "Privacy and Financial Safety",
                "description": "Protect personal and financial information.",
                "order": 2,
                "lessons": [
                    {
                        "lesson_id": "protect-your-data",
                        "title": "Protect Your Financial Data",
                        "summary": "Recognize phishing and secure sensitive information.",
                        "order": 1,
                        "estimated_minutes": 10,
                        "content": (
                            "Never share passwords or verification codes. Verify unexpected "
                            "messages through a trusted channel before responding."
                        ),
                        "quiz_id": "privacy-safety-quiz",
                    }
                ],
            },
        }
    )


_quizzes: dict[str, dict[str, Any]] = {
    "needs-wants-quiz": {
        "quiz_id": "needs-wants-quiz",
        "lesson_id": "needs-wants",
        "title": "Needs and Wants Check",
        "questions": [
            {
                "question_id": "nw-1",
                "prompt": "Which item is usually a need?",
                "options": [
                    {"option_id": "a", "text": "Rent"},
                    {"option_id": "b", "text": "Movie tickets"},
                ],
                "correct_option_id": "a",
            }
        ],
        "passing_score": 70,
    },
    "privacy-safety-quiz": {
        "quiz_id": "privacy-safety-quiz",
        "lesson_id": "protect-your-data",
        "title": "Financial Safety Check",
        "questions": [
            {
                "question_id": "ps-1",
                "prompt": "What should you do after an unexpected account alert?",
                "options": [
                    {"option_id": "a", "text": "Use a verified official website"},
                    {"option_id": "b", "text": "Send a password in the alert reply"},
                ],
                "correct_option_id": "a",
            }
        ],
        "passing_score": 70,
    },
}


def reset_stores() -> None:
    with _lock:
        _modules.clear()
        _lesson_completion.clear()
        _attempts.clear()
        _seeded_content()


def list_modules(user_id: str) -> list[dict[str, Any]]:
    _seeded_content()
    result: list[dict[str, Any]] = []
    completed = _lesson_completion.get(user_id, set())
    with _lock:
        for module in sorted(_modules.values(), key=lambda item: item["order"]):
            lessons = _lesson_summaries(module, completed)
            progress = _module_progress(module, completed)
            result.append(
                {
                    "module_id": module["module_id"],
                    "title": module["title"],
                    "description": module["description"],
                    "order": module["order"],
                    "lesson_count": len(lessons),
                    "lessons": lessons,
                    "progress_percent": progress,
                }
            )
    return result


def get_module(user_id: str, module_id: str) -> dict[str, Any] | None:
    _seeded_content()
    module = _modules.get(module_id)
    if module is None:
        return None
    completed = _lesson_completion.get(user_id, set())
    lessons = _lesson_summaries(module, completed)
    return {
        "module_id": module["module_id"],
        "title": module["title"],
        "description": module["description"],
        "order": module["order"],
        "lesson_count": len(lessons),
        "lessons": lessons,
        "progress_percent": _module_progress(module, completed),
    }


def _lesson_summaries(module: dict[str, Any], completed: set[str]) -> list[dict[str, Any]]:
    summaries = []
    for lesson in sorted(module["lessons"], key=lambda item: item["order"]):
        summaries.append(
            {
                "lesson_id": lesson["lesson_id"],
                "module_id": module["module_id"],
                "title": lesson["title"],
                "summary": lesson["summary"],
                "order": lesson["order"],
                "estimated_minutes": lesson["estimated_minutes"],
                "is_completed": lesson["lesson_id"] in completed,
            }
        )
    return summaries


def _module_progress(module: dict[str, Any], completed: set[str]) -> int:
    lesson_ids = [lesson["lesson_id"] for lesson in module["lessons"]]
    if not lesson_ids:
        return 0
    return round(100 * sum(item in completed for item in lesson_ids) / len(lesson_ids))


def list_lessons(user_id: str, module_id: str | None = None) -> list[dict[str, Any]]:
    _seeded_content()
    completed = _lesson_completion.get(user_id, set())
    lessons: list[dict[str, Any]] = []
    for module in sorted(_modules.values(), key=lambda item: item["order"]):
        if module_id is not None and module["module_id"] != module_id:
            continue
        lessons.extend(_lesson_summaries(module, completed))
    return lessons


def get_lesson(user_id: str, lesson_id: str) -> dict[str, Any] | None:
    _seeded_content()
    completed = _lesson_completion.get(user_id, set())
    for module in _modules.values():
        for lesson in module["lessons"]:
            if lesson["lesson_id"] == lesson_id:
                detail = {
                    "lesson_id": lesson["lesson_id"],
                    "module_id": module["module_id"],
                    "title": lesson["title"],
                    "summary": lesson["summary"],
                    "order": lesson["order"],
                    "estimated_minutes": lesson["estimated_minutes"],
                    "is_completed": lesson_id in completed,
                    "content": lesson["content"],
                    "quiz_id": lesson.get("quiz_id"),
                }
                return detail
    return None


def mark_lesson_complete(user_id: str, lesson_id: str) -> dict[str, Any] | None:
    if get_lesson(user_id, lesson_id) is None:
        return None
    with _lock:
        _lesson_completion.setdefault(user_id, set()).add(lesson_id)
    return get_lesson(user_id, lesson_id)


def get_quiz(quiz_id: str) -> dict[str, Any] | None:
    _seeded_content()
    quiz = _quizzes.get(quiz_id)
    if quiz is None:
        return None
    # Deliberately omit correct_option_id and passing_score before submission.
    return {
        "quiz_id": quiz["quiz_id"],
        "lesson_id": quiz["lesson_id"],
        "title": quiz["title"],
        "questions": [
            {
                "question_id": question["question_id"],
                "prompt": question["prompt"],
                "options": [
                    {"option_id": option["option_id"], "text": option["text"]}
                    for option in question["options"]
                ],
            }
            for question in quiz["questions"]
        ],
    }


def submit_quiz(user_id: str, quiz_id: str, answers: list[dict[str, str]]) -> dict[str, Any]:
    quiz = _quizzes.get(quiz_id)
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    questions = {question["question_id"]: question for question in quiz["questions"]}
    if len({answer["question_id"] for answer in answers}) != len(answers):
        raise HTTPException(status_code=400, detail="Duplicate quiz answers are not allowed.")

    results: list[dict[str, Any]] = []
    correct_answers = 0
    for answer in answers:
        question = questions.get(answer["question_id"])
        if question is None:
            raise HTTPException(status_code=400, detail="Unknown quiz question.")
        valid_options = {option["option_id"] for option in question["options"]}
        if answer["selected_option_id"] not in valid_options:
            raise HTTPException(status_code=400, detail="Invalid quiz option.")
        is_correct = answer["selected_option_id"] == question["correct_option_id"]
        correct_answers += int(is_correct)
        results.append(
            {
                "question_id": question["question_id"],
                "selected_option_id": answer["selected_option_id"],
                "correct_option_id": question["correct_option_id"],
                "is_correct": is_correct,
            }
        )

    total = len(quiz["questions"])
    answered = {answer["question_id"] for answer in answers}
    missing = set(questions) - answered
    if missing:
        raise HTTPException(status_code=400, detail="Answers are required for every question.")

    score = round(100 * correct_answers / total) if total else 0
    attempt = {
        "attempt_id": str(uuid4()),
        "quiz_id": quiz_id,
        "user_id": user_id,
        "score": score,
        "total_questions": total,
        "correct_answers": correct_answers,
        "passed": score >= int(quiz.get("passing_score", 70)),
        "results": results,
        "submitted_at": _utc_now(),
    }
    with _lock:
        _attempts.setdefault(user_id, []).append(attempt)
    return attempt


def get_attempt(user_id: str, attempt_id: str) -> dict[str, Any] | None:
    for attempt in _attempts.get(user_id, []):
        if attempt["attempt_id"] == attempt_id:
            return attempt
    return None


def get_progress(user_id: str) -> dict[str, Any]:
    _seeded_content()
    completed = _lesson_completion.get(user_id, set())
    total_lessons = sum(len(module["lessons"]) for module in _modules.values())
    completed_count = sum(
        lesson_id in completed
        for module in _modules.values()
        for lesson in module["lessons"]
        if (lesson_id := lesson["lesson_id"])
    )
    attempts = _attempts.get(user_id, [])
    passed = sum(bool(attempt["passed"]) for attempt in attempts)
    return {
        "user_id": user_id,
        "completed_lessons": completed_count,
        "total_lessons": total_lessons,
        "progress_percent": (
            round(100 * completed_count / total_lessons) if total_lessons else 0
        ),
        "passed_quizzes": passed,
        "attempt_count": len(attempts),
    }


# Compatibility class for service-oriented callers and unit tests.
class LearningService:
    def list_modules(self, user_id: str) -> list[dict[str, Any]]:
        return list_modules(user_id)

    def get_module(self, user_id: str, module_id: str) -> dict[str, Any] | None:
        return get_module(user_id, module_id)

    def list_lessons(
        self, user_id: str, module_id: str | None = None
    ) -> list[dict[str, Any]]:
        return list_lessons(user_id, module_id)

    def get_lesson(self, user_id: str, lesson_id: str) -> dict[str, Any] | None:
        return get_lesson(user_id, lesson_id)

    def mark_lesson_complete(
        self, user_id: str, lesson_id: str
    ) -> dict[str, Any] | None:
        return mark_lesson_complete(user_id, lesson_id)

    def get_quiz(self, quiz_id: str) -> dict[str, Any] | None:
        return get_quiz(quiz_id)

    def submit_quiz(
        self, user_id: str, quiz_id: str, answers: list[dict[str, str]]
    ) -> dict[str, Any]:
        return submit_quiz(user_id, quiz_id, answers)

    def get_attempt(self, user_id: str, attempt_id: str) -> dict[str, Any] | None:
        return get_attempt(user_id, attempt_id)

    def get_progress(self, user_id: str) -> dict[str, Any]:
        return get_progress(user_id)
