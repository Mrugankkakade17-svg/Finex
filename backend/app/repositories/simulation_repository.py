"""Persistent owner-scoped storage for Monte Carlo simulation runs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from app.config.settings import Settings, get_settings


class SimulationRepositoryError(RuntimeError):
    """Raised when a saved simulation cannot be read or written."""


class SimulationRepository:
    """Persist simulation inputs and complete results for their owning principal."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.db_path = Path(db_path) if db_path is not None else self.settings.local_db_path

    def _use_postgres(self) -> bool:
        return self.settings.app_persistence == "postgresql" and bool(
            self.settings.app_database_url
        )

    def _postgres_engine(self):
        from sqlalchemy import create_engine
        from sqlalchemy.engine import make_url

        url = make_url(self.settings.app_database_url)
        if url.get_backend_name() not in {"postgres", "postgresql"}:
            raise ValueError("Simulation persistence requires a PostgreSQL database URL")
        return create_engine(url.set(drivername="postgresql+psycopg"), pool_pre_ping=True)

    @contextmanager
    def _sqlite_connection(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS simulation_runs (
                user_id TEXT NOT NULL,
                run_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                config_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                PRIMARY KEY (user_id, run_id)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_simulation_runs_user_created "
            "ON simulation_runs(user_id, created_at DESC, run_id DESC)"
        )
        connection.commit()
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _decode_json(value: Any) -> Any:
        if isinstance(value, str):
            return json.loads(value)
        return value

    @classmethod
    def _row_to_dict(cls, row: Any) -> dict[str, Any]:
        return {
            "run_id": str(row["run_id"]),
            "created_at": row["created_at"].isoformat()
            if isinstance(row["created_at"], datetime)
            else str(row["created_at"]),
            "config": cls._decode_json(row["config_json"]),
            "result": cls._decode_json(row["result_json"]),
        }

    def create(
        self,
        user_id: str,
        run_id: str,
        created_at: str,
        config: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        config_json = json.dumps(config, separators=(",", ":"), allow_nan=False)
        result_json = json.dumps(result, separators=(",", ":"), allow_nan=False)
        try:
            if self._use_postgres():
                from sqlalchemy import text

                engine = self._postgres_engine()
                try:
                    with engine.begin() as connection:
                        connection.execute(
                            text(
                                """
                                INSERT INTO finex.simulation_runs (
                                    user_id, run_id, created_at, config_json, result_json
                                ) VALUES (
                                    :user_id, :run_id, CAST(:created_at AS TIMESTAMPTZ),
                                    CAST(:config_json AS JSONB), CAST(:result_json AS JSONB)
                                )
                                """
                            ),
                            {
                                "user_id": user_id,
                                "run_id": run_id,
                                "created_at": created_at,
                                "config_json": config_json,
                                "result_json": result_json,
                            },
                        )
                finally:
                    engine.dispose()
                return

            with self._sqlite_connection() as connection, connection:
                connection.execute(
                    """
                    INSERT INTO simulation_runs
                        (user_id, run_id, created_at, config_json, result_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, run_id, created_at, config_json, result_json),
                )
        except Exception as exc:
            raise SimulationRepositoryError("Unable to save simulation run") from exc

    def list_for_user(self, user_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        try:
            if self._use_postgres():
                from sqlalchemy import text

                engine = self._postgres_engine()
                try:
                    with engine.connect() as connection:
                        rows = (
                            connection.execute(
                                text(
                                    """
                                    SELECT run_id, created_at, config_json, result_json
                                    FROM finex.simulation_runs
                                    WHERE user_id = :user_id
                                    ORDER BY created_at DESC, run_id DESC
                                    LIMIT :limit
                                    """
                                ),
                                {"user_id": user_id, "limit": limit},
                            )
                            .mappings()
                            .all()
                        )
                        return [self._row_to_dict(row) for row in rows]
                finally:
                    engine.dispose()

            with self._sqlite_connection() as connection:
                rows = connection.execute(
                    """
                    SELECT run_id, created_at, config_json, result_json
                    FROM simulation_runs
                    WHERE user_id = ?
                    ORDER BY created_at DESC, run_id DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
                return [self._row_to_dict(row) for row in rows]
        except Exception as exc:
            raise SimulationRepositoryError("Unable to list saved simulation runs") from exc

    def get_for_user(self, user_id: str, run_id: str) -> dict[str, Any] | None:
        try:
            if self._use_postgres():
                from sqlalchemy import text

                engine = self._postgres_engine()
                try:
                    with engine.connect() as connection:
                        row = (
                            connection.execute(
                                text(
                                    """
                                    SELECT run_id, created_at, config_json, result_json
                                    FROM finex.simulation_runs
                                    WHERE user_id = :user_id AND run_id = :run_id
                                    """
                                ),
                                {"user_id": user_id, "run_id": run_id},
                            )
                            .mappings()
                            .first()
                        )
                        return self._row_to_dict(row) if row is not None else None
                finally:
                    engine.dispose()

            with self._sqlite_connection() as connection:
                row = connection.execute(
                    """
                    SELECT run_id, created_at, config_json, result_json
                    FROM simulation_runs
                    WHERE user_id = ? AND run_id = ?
                    """,
                    (user_id, run_id),
                ).fetchone()
                return self._row_to_dict(row) if row is not None else None
        except Exception as exc:
            raise SimulationRepositoryError("Unable to retrieve saved simulation run") from exc

    def delete_for_user(self, user_id: str, run_id: str) -> bool:
        try:
            if self._use_postgres():
                from sqlalchemy import text

                engine = self._postgres_engine()
                try:
                    with engine.begin() as connection:
                        result = connection.execute(
                            text(
                                """
                                DELETE FROM finex.simulation_runs
                                WHERE user_id = :user_id AND run_id = :run_id
                                """
                            ),
                            {"user_id": user_id, "run_id": run_id},
                        )
                        return result.rowcount == 1
                finally:
                    engine.dispose()

            with self._sqlite_connection() as connection, connection:
                result = connection.execute(
                    "DELETE FROM simulation_runs WHERE user_id = ? AND run_id = ?",
                    (user_id, run_id),
                )
                return result.rowcount == 1
        except Exception as exc:
            raise SimulationRepositoryError("Unable to delete saved simulation run") from exc


__all__ = ["SimulationRepository", "SimulationRepositoryError"]
