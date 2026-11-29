"""Persistent, user-scoped repository for learning lesson progress and quiz attempts.

Supports both SQLite (local dev) and PostgreSQL (production).  All mutable
learning state (lesson completions and quiz attempts) is stored here; the
read-only content catalog (modules / lessons / quizzes) remains in-process and
is idempotently seeded into PostgreSQL when FK-referenced rows are written.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy.engine import Engine

from app.config.settings import get_settings


class LearningRepository:
    """Dual-backend (SQLite / PostgreSQL) store for learning user data."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.settings = get_settings()
        self.db_path = Path(db_path) if db_path is not None else self.settings.local_db_path

    # ------------------------------------------------------------------
    # Backend selection
    # ------------------------------------------------------------------

    @property
    def _use_postgres(self) -> bool:
        return bool(
            self.settings.app_persistence == "postgresql" and self.settings.app_database_url
        )

    def _postgres_engine(self) -> Engine:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import make_url

        url = make_url(self.settings.app_database_url)
        if url.get_backend_name() not in {"postgres", "postgresql"}:
            raise ValueError("Learning persistence requires a PostgreSQL database URL")
        return create_engine(url.set(drivername="postgresql+psycopg"))

    @staticmethod
    def _ensure_postgres_catalog(conn: Any) -> None:
        """Idempotently seed static catalog rows required by FK constraints in Postgres."""
        from sqlalchemy import text

        from app.services.learning_service import _modules, _quizzes

        for module in _modules.values():
            conn.execute(
                text(
                    """
                    INSERT INTO finex.learning_modules
                        (module_id, title, description, display_order)
                    VALUES (:mid, :title, :desc, :ord)
                    ON CONFLICT (module_id) DO NOTHING
                    """
                ),
                {
                    "mid": module["module_id"],
                    "title": module["title"],
                    "desc": module["description"],
                    "ord": module["order"],
                },
            )
            for lesson in module["lessons"]:
                conn.execute(
                    text(
                        """
                        INSERT INTO finex.learning_lessons
                            (lesson_id, module_id, title, summary, content,
                             display_order, estimated_minutes, quiz_id)
                        VALUES
                            (:lid, :mid, :title, :summary, :content,
                             :ord, :mins, :qid)
                        ON CONFLICT (lesson_id) DO NOTHING
                        """
                    ),
                    {
                        "lid": lesson["lesson_id"],
                        "mid": module["module_id"],
                        "title": lesson["title"],
                        "summary": lesson["summary"],
                        "content": lesson["content"],
                        "ord": lesson["order"],
                        "mins": lesson["estimated_minutes"],
                        "qid": lesson.get("quiz_id"),
                    },
                )
        for quiz in _quizzes.values():
            conn.execute(
                text(
                    """
                    INSERT INTO finex.learning_quizzes
                        (quiz_id, lesson_id, title, passing_score)
                    VALUES (:qid, :lid, :title, :ps)
                    ON CONFLICT (quiz_id) DO NOTHING
                    """
                ),
                {
                    "qid": quiz["quiz_id"],
                    "lid": quiz["lesson_id"],
                    "title": quiz["title"],
                    "ps": int(quiz.get("passing_score", 70)),
                },
            )

    # ------------------------------------------------------------------
    # SQLite connection + schema bootstrap
    # ------------------------------------------------------------------

    @contextmanager
    def _sqlite_conn(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        self._bootstrap_sqlite(conn)
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _bootstrap_sqlite(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS learning_lesson_progress (
                user_id    TEXT NOT NULL,
                lesson_id  TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                PRIMARY KEY (user_id, lesson_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS learning_quiz_attempts (
                attempt_id   TEXT NOT NULL PRIMARY KEY,
                user_id      TEXT NOT NULL,
                quiz_id      TEXT NOT NULL,
                score        INTEGER NOT NULL,
                total_questions INTEGER NOT NULL,
                correct_answers INTEGER NOT NULL,
                passed       INTEGER NOT NULL,
                results_json TEXT NOT NULL,
                submitted_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS ix_llp_user ON learning_lesson_progress(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_lqa_user ON learning_quiz_attempts(user_id)")
        conn.commit()

    # ------------------------------------------------------------------
    # Lesson completion
    # ------------------------------------------------------------------

    def mark_lesson_complete(self, user_id: str, lesson_id: str) -> str:
        """Record completion and return the timestamp (idempotent)."""
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        if self._use_postgres:
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.begin() as conn:
                    self._ensure_postgres_catalog(conn)
                    conn.execute(
                        text(
                            """
                            INSERT INTO finex.learning_lesson_progress
                                (user_id, lesson_id, completed_at)
                            VALUES (:uid, :lid, :ts)
                            ON CONFLICT (user_id, lesson_id) DO NOTHING
                            """
                        ),
                        {"uid": user_id, "lid": lesson_id, "ts": now},
                    )
            finally:
                engine.dispose()
        else:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO learning_lesson_progress
                        (user_id, lesson_id, completed_at)
                    VALUES (?, ?, ?)
                    """,
                    (user_id, lesson_id, now),
                )
                conn.commit()
        return now

    def get_completed_lessons(self, user_id: str) -> set[str]:
        if self._use_postgres:
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as conn:
                    rows = conn.execute(
                        text(
                            """
                            SELECT lesson_id FROM finex.learning_lesson_progress
                            WHERE user_id = :uid
                            """
                        ),
                        {"uid": user_id},
                    ).fetchall()
            finally:
                engine.dispose()
            return {row[0] for row in rows}
        with self._sqlite_conn() as conn:
            rows = conn.execute(
                "SELECT lesson_id FROM learning_lesson_progress WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        return {row[0] for row in rows}

    # ------------------------------------------------------------------
    # Quiz attempts
    # ------------------------------------------------------------------

    def save_attempt(self, attempt: dict[str, Any]) -> None:
        results_json = json.dumps(attempt["results"])
        if self._use_postgres:
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.begin() as conn:
                    self._ensure_postgres_catalog(conn)
                    conn.execute(
                        text(
                            """
                            INSERT INTO finex.learning_quiz_attempts
                                (attempt_id, user_id, quiz_id, score,
                                 passed, answers, submitted_at)
                            VALUES
                                (:aid, :uid, :qid, :sc, :ps, CAST(:ans AS jsonb), :ts)
                            """
                        ),
                        {
                            "aid": attempt["attempt_id"],
                            "uid": attempt["user_id"],
                            "qid": attempt["quiz_id"],
                            "sc": attempt["score"],
                            "ps": bool(attempt["passed"]),
                            "ans": results_json,
                            "ts": attempt["submitted_at"],
                        },
                    )
            finally:
                engine.dispose()
        else:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO learning_quiz_attempts
                        (attempt_id, user_id, quiz_id, score, total_questions,
                         correct_answers, passed, results_json, submitted_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        attempt["attempt_id"],
                        attempt["user_id"],
                        attempt["quiz_id"],
                        attempt["score"],
                        attempt["total_questions"],
                        attempt["correct_answers"],
                        int(attempt["passed"]),
                        results_json,
                        attempt["submitted_at"],
                    ),
                )
                conn.commit()

    def get_attempt(self, user_id: str, attempt_id: str) -> dict[str, Any] | None:
        if self._use_postgres:
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as conn:
                    row = conn.execute(
                        text(
                            """
                            SELECT attempt_id, user_id, quiz_id, score,
                                   passed, answers, submitted_at
                            FROM finex.learning_quiz_attempts
                            WHERE user_id = :uid AND attempt_id = :aid
                            """
                        ),
                        {"uid": user_id, "aid": attempt_id},
                    ).fetchone()
            finally:
                engine.dispose()
            return self._pg_row_to_attempt(row) if row is not None else None
        with self._sqlite_conn() as conn:
            row = conn.execute(
                """
                SELECT attempt_id, user_id, quiz_id, score, total_questions,
                       correct_answers, passed, results_json, submitted_at
                FROM learning_quiz_attempts
                WHERE user_id = ? AND attempt_id = ?
                """,
                (user_id, attempt_id),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_attempt(row)

    def list_attempts_for_user(self, user_id: str) -> list[dict[str, Any]]:
        if self._use_postgres:
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as conn:
                    rows = conn.execute(
                        text(
                            """
                            SELECT attempt_id, user_id, quiz_id, score,
                                   passed, answers, submitted_at
                            FROM finex.learning_quiz_attempts
                            WHERE user_id = :uid
                            ORDER BY submitted_at
                            """
                        ),
                        {"uid": user_id},
                    ).fetchall()
            finally:
                engine.dispose()
            return [self._pg_row_to_attempt(row) for row in rows]
        with self._sqlite_conn() as conn:
            rows = conn.execute(
                """
                SELECT attempt_id, user_id, quiz_id, score, total_questions,
                       correct_answers, passed, results_json, submitted_at
                FROM learning_quiz_attempts
                WHERE user_id = ?
                ORDER BY submitted_at
                """,
                (user_id,),
            ).fetchall()
        return [self._row_to_attempt(row) for row in rows]

    @staticmethod
    def _row_to_attempt(row: Any) -> dict[str, Any]:
        return {
            "attempt_id": row[0],
            "user_id": row[1],
            "quiz_id": row[2],
            "score": row[3],
            "total_questions": row[4],
            "correct_answers": row[5],
            "passed": bool(row[6]),
            "results": json.loads(row[7]),
            "submitted_at": row[8],
        }

    @staticmethod
    def _pg_row_to_attempt(row: Any) -> dict[str, Any]:
        raw_results = row[5]
        results = json.loads(raw_results) if isinstance(raw_results, str) else list(raw_results)
        submitted_at = row[6]
        if isinstance(submitted_at, datetime):
            submitted_at = submitted_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        return {
            "attempt_id": row[0],
            "user_id": row[1],
            "quiz_id": row[2],
            "score": row[3],
            "total_questions": len(results),
            "correct_answers": sum(1 for r in results if r.get("is_correct")),
            "passed": bool(row[4]),
            "results": results,
            "submitted_at": str(submitted_at),
        }

    # ------------------------------------------------------------------
    # Privacy: bulk export & deletion
    # ------------------------------------------------------------------

    def export_user_data(self, user_id: str) -> dict[str, Any]:
        """Return all learning data for a user (for GDPR export)."""
        completed = sorted(self.get_completed_lessons(user_id))
        attempts = self.list_attempts_for_user(user_id)
        return {
            "completed_lesson_ids": completed,
            "quiz_attempts": attempts,
        }

    def delete_user_data(self, user_id: str) -> None:
        """Hard-delete all learning data for a user (for GDPR erasure)."""
        if self._use_postgres:
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("DELETE FROM finex.learning_lesson_progress WHERE user_id = :uid"),
                        {"uid": user_id},
                    )
                    conn.execute(
                        text("DELETE FROM finex.learning_quiz_attempts WHERE user_id = :uid"),
                        {"uid": user_id},
                    )
            finally:
                engine.dispose()
        else:
            with self._sqlite_conn() as conn:
                conn.execute("DELETE FROM learning_lesson_progress WHERE user_id = ?", (user_id,))
                conn.execute("DELETE FROM learning_quiz_attempts WHERE user_id = ?", (user_id,))
                conn.commit()


# Module-level singleton used by the service layer (swappable in tests).
learning_repository = LearningRepository()
