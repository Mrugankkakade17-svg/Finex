import re
from pathlib import Path

from app.schemas.learning import LearningModule, Quiz
from app.services import learning_service


def get_repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def test_learning_library_has_expected_modules_and_items():
    learning_dir = get_repo_root() / "data" / "learning"
    modules = sorted(learning_dir.glob("*.md"))

    assert len(modules) >= 3
    assert {path.name for path in modules} >= {
        "budgeting-basics.md",
        "investing-foundations.md",
        "suitability-and-risk.md",
    }

    for module in modules:
        text = module.read_text(encoding="utf-8")
        assert re.search(r"^# .+\n", text)
        assert re.search(r"^Source: \S.+$", text, re.MULTILINE)
        assert re.search(r"^Licence: \S.+$", text, re.MULTILINE)

        lesson_and_quiz_sections = re.split(r"(?=^## )", text, flags=re.MULTILINE)[1:]
        assert len(lesson_and_quiz_sections) >= 4
        for section in lesson_and_quiz_sections:
            assert re.search(r"^Source: \S.+$", section, re.MULTILINE), (
                f"{module.name} contains an item without Source metadata"
            )
            assert re.search(r"^Licence: \S.+$", section, re.MULTILINE), (
                f"{module.name} contains an item without Licence metadata"
            )
            if section.startswith("## Quiz "):
                questions = re.split(r"(?m)^\d+\.\s+.+$", section)[1:]
                assert questions, f"{module.name} contains an empty quiz bank"
                for question in questions:
                    assert re.search(r"^   - Source: \S.+$", question, re.MULTILINE), (
                        f"{module.name} contains a quiz question without Source metadata"
                    )
                    assert re.search(r"^   - Licence: \S.+$", question, re.MULTILINE), (
                        f"{module.name} contains a quiz question without Licence metadata"
                    )


def test_each_quiz_question_has_answer_and_explanation():
    learning_dir = get_repo_root() / "data" / "learning"

    for module in learning_dir.glob("*.md"):
        text = module.read_text(encoding="utf-8")
        quiz_sections = [
            section
            for section in re.split(r"(?=^## )", text, flags=re.MULTILINE)[1:]
            if section.startswith("## Quiz ")
        ]
        assert quiz_sections, f"{module.name} has no quiz bank"

        for quiz in quiz_sections:
            questions = re.findall(r"(?m)^(\d+)\. ", quiz)
            assert len(questions) >= 3, f"{module.name} must contain at least three questions"
            assert len(set(questions)) == len(questions)

            for answer in re.findall(r"(?m)^   - Answer: ([A-D])$", quiz):
                assert answer in {"A", "B", "C", "D"}
            assert len(re.findall(r"(?m)^   - Answer: ([A-D])$", quiz)) == len(questions)
            assert len(re.findall(r"(?m)^   - Explanation: .+$", quiz)) == len(questions)


def test_authored_markdown_is_in_learning_api_catalog(monkeypatch):
    class EmptyLearningRepository:
        def get_completed_lessons(self, user_id: str) -> set[str]:
            return set()

    monkeypatch.setattr(learning_service, "learning_repository", EmptyLearningRepository())

    modules = learning_service.list_modules("learner")
    module_ids = {module["module_id"] for module in modules}
    assert {
        "budgeting-basics",
        "privacy-and-safety",
        "investing-foundations",
        "suitability-and-risk",
    } <= module_ids

    budgeting = learning_service.get_module("learner", "budgeting-basics")
    assert budgeting is not None
    lesson_orders = [lesson["order"] for lesson in budgeting["lessons"]]
    assert lesson_orders == sorted(set(lesson_orders))

    investing = learning_service.get_module("learner", "investing-foundations")
    assert investing is not None
    assert investing["source"]
    assert investing["licence"]
    assert len(investing["lessons"]) == 3
    assert all(lesson["source"] and lesson["licence"] for lesson in investing["lessons"])
    LearningModule(**investing)

    quiz_data = learning_service.get_quiz("investing-foundations-quiz")
    assert quiz_data is not None
    quiz = Quiz(**quiz_data).model_dump()
    assert quiz["source"]
    assert quiz["licence"]
    assert len(quiz["questions"]) == 3
    for question in quiz["questions"]:
        assert question["source"]
        assert question["licence"]
        assert "correct_option_id" not in question
    assert "passing_score" not in quiz
