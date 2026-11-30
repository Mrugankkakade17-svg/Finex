"""Authoritative local learning module, quiz attempt, and progress service.

All mutable user state (lesson completions, quiz attempts) is now delegated to
LearningRepository, which persists to SQLite (local) or PostgreSQL (production).
The read-only content catalog (modules / lessons / quizzes) remains in-process.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.repositories.learning_repository import LearningRepository, learning_repository


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _slugify(value: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", value.lower())).strip("-")


def _metadata(lines: list[str], context: str) -> tuple[dict[str, str], list[str]]:
    metadata: dict[str, str] = {}
    content: list[str] = []
    for line in lines:
        match = re.match(r"^\s*(?:-\s*)?(Source|Licence|Description):\s*(\S.*)$", line)
        if match:
            key = match.group(1).lower()
            if key in metadata:
                raise ValueError(f"{context}: duplicate {match.group(1)} metadata")
            metadata[key] = match.group(2).strip()
        else:
            content.append(line)
    for key in ("source", "licence"):
        if not metadata.get(key):
            raise ValueError(f"{context}: missing {key.title()} metadata")
    return metadata, content


def _parse_quiz_section(lines: list[str], module_id: str, source_path: Path) -> dict[str, Any]:
    title_match = re.match(r"^Quiz \d+:\s*(.+)$", lines[0].strip())
    if title_match is None:
        raise ValueError(f"{source_path}: quiz heading must use 'Quiz N: Title' format")

    question_blocks: list[tuple[int, str, list[str]]] = []
    active_question: tuple[int, str, list[str]] | None = None
    header_lines: list[str] = []
    for line in lines[1:]:
        question_match = re.match(r"^(\d+)\.\s+(.+)$", line)
        if question_match:
            if active_question is not None:
                question_blocks.append(active_question)
            active_question = (
                int(question_match.group(1)),
                question_match.group(2).strip(),
                [],
            )
        elif active_question is None:
            header_lines.append(line)
        else:
            active_question[2].append(line)
    if active_question is not None:
        question_blocks.append(active_question)
    if not question_blocks:
        raise ValueError(f"{source_path}: quiz bank contains no questions")

    quiz_metadata, _ = _metadata(header_lines, f"{source_path}: quiz bank")
    questions: list[dict[str, Any]] = []
    seen_numbers: set[int] = set()
    for number, prompt, question_lines in question_blocks:
        if number in seen_numbers:
            raise ValueError(f"{source_path}: duplicate question number {number}")
        seen_numbers.add(number)
        question_metadata, _ = _metadata(question_lines, f"{source_path}: question {number}")
        options: list[dict[str, str]] = []
        answer: str | None = None
        explanation: str | None = None
        for line in question_lines:
            option_match = re.match(r"^\s+- ([A-D])\.\s+(.+)$", line)
            answer_match = re.match(r"^\s+- Answer:\s*([A-D])\s*$", line)
            explanation_match = re.match(r"^\s+- Explanation:\s*(\S.*)$", line)
            if option_match:
                option_id = option_match.group(1).lower()
                if any(option["option_id"] == option_id for option in options):
                    raise ValueError(
                        f"{source_path}: duplicate option {option_id} in question {number}"
                    )
                options.append({"option_id": option_id, "text": option_match.group(2).strip()})
            elif answer_match:
                if answer is not None:
                    raise ValueError(f"{source_path}: duplicate answer in question {number}")
                answer = answer_match.group(1).lower()
            elif explanation_match:
                if explanation is not None:
                    raise ValueError(f"{source_path}: duplicate explanation in question {number}")
                explanation = explanation_match.group(1).strip()

        option_ids = {option["option_id"] for option in options}
        if len(options) < 2 or answer not in option_ids or not explanation:
            raise ValueError(
                f"{source_path}: question {number} needs options, a valid answer, "
                "and an explanation"
            )

        questions.append(
            {
                "question_id": f"{module_id}-q{number}",
                "prompt": prompt,
                "options": options,
                "correct_option_id": answer,
                "explanation": explanation,
                "source": question_metadata["source"],
                "licence": question_metadata["licence"],
            }
        )

    return {
        "quiz_id": f"{module_id}-quiz",
        "lesson_id": "",
        "title": title_match.group(1).strip(),
        "questions": questions,
        "passing_score": 70,
        "source": quiz_metadata["source"],
        "licence": quiz_metadata["licence"],
    }


def _parse_learning_module(source_path: Path, order: int) -> tuple[dict[str, Any], dict[str, Any]]:
    lines = source_path.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError(f"{source_path}: expected a Markdown H1 module title")

    module_id = source_path.stem
    module_title = lines[0][2:].strip()
    sections = re.split(r"(?m)^##\s+", "\n".join(lines[1:]))
    module_metadata, _ = _metadata(sections[0].splitlines(), f"{source_path}: module")
    description = module_metadata.pop("description", "Educational lessons and quizzes.")
    lessons: list[dict[str, Any]] = []
    quiz: dict[str, Any] | None = None

    for section in sections[1:]:
        section_lines = section.splitlines()
        if not section_lines:
            continue
        heading = section_lines[0].strip()
        lesson_match = re.match(r"^Lesson \d+:\s*(.+)$", heading)
        if lesson_match:
            lesson_number_match = re.match(r"^Lesson (\d+):", heading)
            assert lesson_number_match is not None
            metadata, body_lines = _metadata(section_lines[1:], f"{source_path}: {heading}")
            content = "\n".join(body_lines).strip()
            if not content:
                raise ValueError(f"{source_path}: {heading} has no lesson content")
            summary = content.split("\n", 1)[0].strip()
            lessons.append(
                {
                    "lesson_id": f"{module_id}-{_slugify(lesson_match.group(1))}",
                    "title": lesson_match.group(1).strip(),
                    "summary": summary,
                    "order": int(lesson_number_match.group(1)),
                    "estimated_minutes": 5,
                    "content": content,
                    "quiz_id": None,
                    "source": metadata["source"],
                    "licence": metadata["licence"],
                }
            )
        elif heading.startswith("Quiz "):
            if quiz is not None:
                raise ValueError(f"{source_path}: only one quiz bank per module is supported")
            quiz = _parse_quiz_section(section_lines, module_id, source_path)
        else:
            raise ValueError(f"{source_path}: unsupported section heading {heading!r}")

    if not lessons or quiz is None:
        raise ValueError(f"{source_path}: module needs lessons and one quiz bank")
    quiz["lesson_id"] = lessons[-1]["lesson_id"]
    lessons[-1]["quiz_id"] = quiz["quiz_id"]
    return (
        {
            "module_id": module_id,
            "title": module_title,
            "description": description,
            "order": order,
            "lessons": lessons,
            "source": module_metadata["source"],
            "licence": module_metadata["licence"],
        },
        quiz,
    )


# ---------------------------------------------------------------------------
# Read-only content catalog (static seed data)
# ---------------------------------------------------------------------------

_modules: dict[str, dict[str, Any]] = {
    "budgeting-basics": {
        "module_id": "budgeting-basics",
        "title": "Budgeting Basics",
        "description": "Build a practical monthly spending plan.",
        "order": 1,
        "source": "FinEx-authored educational content",
        "licence": "Apache-2.0 (FinEx-authored)",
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
                "source": "FinEx-authored educational content",
                "licence": "Apache-2.0 (FinEx-authored)",
            }
        ],
    },
    "privacy-and-safety": {
        "module_id": "privacy-and-safety",
        "title": "Privacy and Financial Safety",
        "description": "Protect personal and financial information.",
        "order": 2,
        "source": "FinEx-authored educational content",
        "licence": "Apache-2.0 (FinEx-authored)",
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
                "source": "FinEx-authored educational content",
                "licence": "Apache-2.0 (FinEx-authored)",
            }
        ],
    },
}

_quizzes: dict[str, dict[str, Any]] = {
    "needs-wants-quiz": {
        "quiz_id": "needs-wants-quiz",
        "lesson_id": "needs-wants",
        "title": "Needs and Wants Check",
        "source": "FinEx-authored quiz bank",
        "licence": "Apache-2.0 (FinEx-authored)",
        "questions": [
            {
                "question_id": "nw-1",
                "prompt": "Which item is usually a need?",
                "options": [
                    {"option_id": "a", "text": "Rent"},
                    {"option_id": "b", "text": "Movie tickets"},
                ],
                "correct_option_id": "a",
                "source": "FinEx-authored question",
                "licence": "Apache-2.0 (FinEx-authored)",
            }
        ],
        "passing_score": 70,
    },
    "privacy-safety-quiz": {
        "quiz_id": "privacy-safety-quiz",
        "lesson_id": "protect-your-data",
        "title": "Financial Safety Check",
        "source": "FinEx-authored quiz bank",
        "licence": "Apache-2.0 (FinEx-authored)",
        "questions": [
            {
                "question_id": "ps-1",
                "prompt": "What should you do after an unexpected account alert?",
                "options": [
                    {"option_id": "a", "text": "Use a verified official website"},
                    {"option_id": "b", "text": "Send a password in the alert reply"},
                ],
                "correct_option_id": "a",
                "source": "FinEx-authored question",
                "licence": "Apache-2.0 (FinEx-authored)",
            }
        ],
        "passing_score": 70,
    },
}


def _register_authored_learning_content() -> None:
    content_dir = Path(__file__).resolve().parents[3] / "data" / "learning"
    module_order = {
        "budgeting-basics": 1,
        "investing-foundations": 3,
        "suitability-and-risk": 4,
    }
    for source_path in sorted(content_dir.glob("*.md")):
        order = module_order.get(source_path.stem)
        if order is None:
            raise ValueError(f"{source_path}: no catalogue order configured for learning module")
        module, quiz = _parse_learning_module(source_path, order)
        existing = _modules.get(module["module_id"])
        if existing is None:
            _modules[module["module_id"]] = module
        else:
            if existing["title"] != module["title"]:
                raise ValueError(f"{source_path}: title conflicts with existing module")
            existing["description"] = module["description"]
            existing["source"] = module["source"]
            existing["licence"] = module["licence"]
            next_order = max(lesson["order"] for lesson in existing["lessons"]) + 1
            for lesson in module["lessons"]:
                lesson["order"] += next_order - 1
            existing["lessons"].extend(module["lessons"])
        if quiz["quiz_id"] in _quizzes:
            raise ValueError(f"{source_path}: duplicate quiz id {quiz['quiz_id']}")
        _quizzes[quiz["quiz_id"]] = quiz


_register_authored_learning_content()


# ---------------------------------------------------------------------------
# Public API — all stateful calls delegate to repository
# ---------------------------------------------------------------------------


def _get_repo() -> LearningRepository:
    """Return the active repository (swappable in tests)."""
    return learning_repository


def list_modules(user_id: str) -> list[dict[str, Any]]:
    completed = _get_repo().get_completed_lessons(user_id)
    result: list[dict[str, Any]] = []
    for module in sorted(_modules.values(), key=lambda item: item["order"]):
        lessons = _lesson_summaries(module, completed)
        result.append(
            {
                "module_id": module["module_id"],
                "title": module["title"],
                "description": module["description"],
                "order": module["order"],
                "source": module["source"],
                "licence": module["licence"],
                "lesson_count": len(lessons),
                "lessons": lessons,
                "progress_percent": _module_progress(module, completed),
            }
        )
    return result


def get_module(user_id: str, module_id: str) -> dict[str, Any] | None:
    module = _modules.get(module_id)
    if module is None:
        return None
    completed = _get_repo().get_completed_lessons(user_id)
    lessons = _lesson_summaries(module, completed)
    return {
        "module_id": module["module_id"],
        "title": module["title"],
        "description": module["description"],
        "order": module["order"],
        "source": module["source"],
        "licence": module["licence"],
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
                "quiz_id": lesson.get("quiz_id"),
                "source": lesson["source"],
                "licence": lesson["licence"],
            }
        )
    return summaries


def _module_progress(module: dict[str, Any], completed: set[str]) -> int:
    lesson_ids = [lesson["lesson_id"] for lesson in module["lessons"]]
    if not lesson_ids:
        return 0
    return round(100 * sum(item in completed for item in lesson_ids) / len(lesson_ids))


def list_lessons(user_id: str, module_id: str | None = None) -> list[dict[str, Any]]:
    completed = _get_repo().get_completed_lessons(user_id)
    lessons: list[dict[str, Any]] = []
    for module in sorted(_modules.values(), key=lambda item: item["order"]):
        if module_id is not None and module["module_id"] != module_id:
            continue
        lessons.extend(_lesson_summaries(module, completed))
    return lessons


def get_lesson(user_id: str, lesson_id: str) -> dict[str, Any] | None:
    completed = _get_repo().get_completed_lessons(user_id)
    for module in _modules.values():
        for lesson in module["lessons"]:
            if lesson["lesson_id"] == lesson_id:
                return {
                    "lesson_id": lesson["lesson_id"],
                    "module_id": module["module_id"],
                    "title": lesson["title"],
                    "summary": lesson["summary"],
                    "order": lesson["order"],
                    "estimated_minutes": lesson["estimated_minutes"],
                    "is_completed": lesson_id in completed,
                    "content": lesson["content"],
                    "quiz_id": lesson.get("quiz_id"),
                    "source": lesson["source"],
                    "licence": lesson["licence"],
                }
    return None


def mark_lesson_complete(user_id: str, lesson_id: str) -> dict[str, Any] | None:
    if get_lesson(user_id, lesson_id) is None:
        return None
    _get_repo().mark_lesson_complete(user_id, lesson_id)
    return get_lesson(user_id, lesson_id)


def get_quiz(quiz_id: str) -> dict[str, Any] | None:
    quiz = _quizzes.get(quiz_id)
    if quiz is None:
        return None
    # Deliberately omit correct_option_id and passing_score before submission.
    return {
        "quiz_id": quiz["quiz_id"],
        "lesson_id": quiz["lesson_id"],
        "title": quiz["title"],
        "source": quiz["source"],
        "licence": quiz["licence"],
        "questions": [
            {
                "question_id": question["question_id"],
                "prompt": question["prompt"],
                "options": [
                    {"option_id": option["option_id"], "text": option["text"]}
                    for option in question["options"]
                ],
                "source": question["source"],
                "licence": question["licence"],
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
    attempt: dict[str, Any] = {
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
    _get_repo().save_attempt(attempt)
    return attempt


def get_attempt(user_id: str, attempt_id: str) -> dict[str, Any] | None:
    return _get_repo().get_attempt(user_id, attempt_id)


def get_progress(user_id: str) -> dict[str, Any]:
    completed = _get_repo().get_completed_lessons(user_id)
    total_lessons = sum(len(module["lessons"]) for module in _modules.values())
    completed_count = sum(
        lesson_id in completed
        for module in _modules.values()
        for lesson in module["lessons"]
        if (lesson_id := lesson["lesson_id"])
    )
    attempts = _get_repo().list_attempts_for_user(user_id)
    passed = sum(bool(attempt["passed"]) for attempt in attempts)
    return {
        "user_id": user_id,
        "completed_lessons": completed_count,
        "total_lessons": total_lessons,
        "progress_percent": (round(100 * completed_count / total_lessons) if total_lessons else 0),
        "passed_quizzes": passed,
        "attempt_count": len(attempts),
    }


# ---------------------------------------------------------------------------
# Compatibility class — keeps existing router and unit-test call-sites intact
# ---------------------------------------------------------------------------
class LearningService:
    def list_modules(self, user_id: str) -> list[dict[str, Any]]:
        return list_modules(user_id)

    def get_module(self, user_id: str, module_id: str) -> dict[str, Any] | None:
        return get_module(user_id, module_id)

    def list_lessons(self, user_id: str, module_id: str | None = None) -> list[dict[str, Any]]:
        return list_lessons(user_id, module_id)

    def get_lesson(self, user_id: str, lesson_id: str) -> dict[str, Any] | None:
        return get_lesson(user_id, lesson_id)

    def mark_lesson_complete(self, user_id: str, lesson_id: str) -> dict[str, Any] | None:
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
