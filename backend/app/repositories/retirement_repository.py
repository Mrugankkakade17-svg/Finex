"""SQLite and PostgreSQL persistence for principal-owned retirement plans."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence, Sequence, Sequence

from sqlalchemy.engine import Engine

from app.config.settings import get_settings
from app.schemas.retirement import RetirementPlanResponse


class RetirementRepository:
    def __init__(self, db_path: Path | str | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.db_path = Path(db_path) if db_path is not None else settings.local_db_path

    def _use_postgres(self) -> bool:
        return self.settings.app_persistence == "postgresql" and bool(
            self.settings.app_database_url
        )

    def _postgres_engine(self) -> Engine:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import make_url

        url = make_url(self.settings.app_database_url)
        if url.get_backend_name() not in {"postgres", "postgresql"}:
            raise ValueError("Retirement persistence requires a PostgreSQL database URL")
        return create_engine(url.set(drivername="postgresql+psycopg"))

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """CREATE TABLE IF NOT EXISTS retirement_plans (
                user_id TEXT NOT NULL, plan_id TEXT NOT NULL, title TEXT NOT NULL,
                payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, plan_id)
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_retirement_plans_user_created "
            "ON retirement_plans(user_id, created_at)"
        )
        connection.commit()
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _decode(payload: str) -> RetirementPlanResponse:
        return RetirementPlanResponse.model_validate_json(payload)

    def create(self, user_id: str, plan: RetirementPlanResponse) -> RetirementPlanResponse:
        payload = plan.model_dump_json()
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.begin() as pg_connection:
                    pg_connection.execute(
                        text("""INSERT INTO finex.retirement_plans
                            (user_id, plan_id, title, payload_json, created_at)
                            VALUES (:user_id, :plan_id, :title, :payload, :created_at)"""),
                        {
                            "user_id": user_id,
                            "plan_id": plan.plan_id,
                            "title": plan.title,
                            "payload": payload,
                            "created_at": plan.created_at,
                        },
                    )
            finally:
                engine.dispose()
            return plan
        with self._connection() as connection, connection:
            connection.execute(
                "INSERT INTO retirement_plans VALUES (?, ?, ?, ?, ?)",
                (user_id, plan.plan_id, plan.title, payload, plan.created_at.isoformat()),
            )
        return plan

    def list(self, user_id: str) -> list[RetirementPlanResponse]:
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as connection:
                    rows: Sequence[str] = (
                        connection.execute(
                            text(
                                "SELECT payload_json FROM finex.retirement_plans "
                                "WHERE user_id=:user_id ORDER BY created_at, plan_id"
                            ),
                            {"user_id": user_id},
                        )
                        .scalars()
                        .all()
                    )
            finally:
                engine.dispose()
            return [self._decode(row) for row in rows]
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT payload_json FROM retirement_plans WHERE user_id=? "
                "ORDER BY created_at, plan_id",
                (user_id,),
            ).fetchall()
        return [self._decode(row[0]) for row in rows]

    def get(self, user_id: str, plan_id: str) -> RetirementPlanResponse | None:
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as connection:
                    payload = connection.execute(
                        text(
                            "SELECT payload_json FROM finex.retirement_plans "
                            "WHERE user_id=:user_id AND plan_id=:plan_id"
                        ),
                        {"user_id": user_id, "plan_id": plan_id},
                    ).scalar_one_or_none()
            finally:
                engine.dispose()
        else:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT payload_json FROM retirement_plans WHERE user_id=? AND plan_id=?",
                    (user_id, plan_id),
                ).fetchone()
                payload = row[0] if row else None
        return self._decode(payload) if payload is not None else None

    def delete(self, user_id: str, plan_id: str) -> bool:
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.begin() as pg_connection:
                    pg_result = pg_connection.execute(
                        text(
                            "DELETE FROM finex.retirement_plans "
                            "WHERE user_id=:user_id AND plan_id=:plan_id"
                        ),
                        {"user_id": user_id, "plan_id": plan_id},
                    )
                    return pg_result.rowcount == 1
            finally:
                engine.dispose()
        with self._connection() as sqlite_connection, sqlite_connection:
            sqlite_result = sqlite_connection.execute(
                "DELETE FROM retirement_plans WHERE user_id=? AND plan_id=?",
                (user_id, plan_id),
            )
            return sqlite_result.rowcount == 1


retirement_repository = RetirementRepository()
