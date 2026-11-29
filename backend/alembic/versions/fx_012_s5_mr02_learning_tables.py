"""S5-MR02: learning modules, lessons, quizzes, attempts, and progress.

Revision ID: s5mr02_fx012
Revises: s4li02_retirement_plans
"""

from typing import Sequence, Union

from alembic import op

revision: str = "s5mr02_fx012"
down_revision: Union[str, Sequence[str], None] = "s4li02_retirement_plans"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE finex.learning_modules (
            module_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            display_order INTEGER NOT NULL CHECK (display_order >= 0),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE finex.learning_lessons (
            lesson_id TEXT PRIMARY KEY,
            module_id TEXT NOT NULL REFERENCES finex.learning_modules(module_id),
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            content TEXT NOT NULL,
            display_order INTEGER NOT NULL CHECK (display_order >= 0),
            estimated_minutes INTEGER NOT NULL CHECK (estimated_minutes >= 1),
            quiz_id TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE finex.learning_quizzes (
            quiz_id TEXT PRIMARY KEY,
            lesson_id TEXT NOT NULL REFERENCES finex.learning_lessons(lesson_id),
            title TEXT NOT NULL,
            passing_score INTEGER NOT NULL CHECK (passing_score BETWEEN 0 AND 100)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE finex.learning_quiz_questions (
            question_id TEXT PRIMARY KEY,
            quiz_id TEXT NOT NULL REFERENCES finex.learning_quizzes(quiz_id),
            prompt TEXT NOT NULL,
            options JSONB NOT NULL DEFAULT '[]'::jsonb,
            correct_option_id TEXT NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE finex.learning_quiz_attempts (
            attempt_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            quiz_id TEXT NOT NULL REFERENCES finex.learning_quizzes(quiz_id),
            score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
            passed BOOLEAN NOT NULL,
            answers JSONB NOT NULL DEFAULT '[]'::jsonb,
            submitted_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE finex.learning_lesson_progress (
            user_id TEXT NOT NULL,
            lesson_id TEXT NOT NULL REFERENCES finex.learning_lessons(lesson_id),
            completed_at TIMESTAMPTZ,
            PRIMARY KEY (user_id, lesson_id)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_learning_quiz_attempts_user_quiz
        ON finex.learning_quiz_attempts (user_id, quiz_id)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_learning_lesson_progress_user
        ON finex.learning_lesson_progress (user_id)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS finex.ix_learning_lesson_progress_user")
    op.execute("DROP INDEX IF EXISTS finex.ix_learning_quiz_attempts_user_quiz")
    op.execute("DROP TABLE IF EXISTS finex.learning_lesson_progress")
    op.execute("DROP TABLE IF EXISTS finex.learning_quiz_attempts")
    op.execute("DROP TABLE IF EXISTS finex.learning_quiz_questions")
    op.execute("DROP TABLE IF EXISTS finex.learning_quizzes")
    op.execute("DROP TABLE IF EXISTS finex.learning_lessons")
    op.execute("DROP TABLE IF EXISTS finex.learning_modules")

