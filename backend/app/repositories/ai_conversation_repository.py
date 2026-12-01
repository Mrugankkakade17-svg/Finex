"""Persistent, owner-scoped storage for AI conversations and their turns."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy.engine import Engine

from app.config.settings import get_settings
from app.schemas.sprint6_ai_alerts import AIChatResponse


class AIConversationRepository:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.settings = get_settings()
        self.db_path = Path(db_path) if db_path is not None else self.settings.local_db_path

    def _use_postgres(self) -> bool:
        return self.settings.app_persistence == "postgresql" and bool(
            self.settings.app_database_url
        )

    def _postgres_engine(self) -> Engine:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import make_url

        url = make_url(self.settings.app_database_url)
        if url.get_backend_name() not in {"postgres", "postgresql"}:
            raise ValueError("AI conversation persistence requires PostgreSQL")
        return create_engine(url.set(drivername="postgresql+psycopg"))

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """CREATE TABLE IF NOT EXISTS ai_conversations (
                user_id TEXT NOT NULL, conversation_id TEXT NOT NULL, title TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, conversation_id)
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS ai_conversation_messages (
                user_id TEXT NOT NULL, conversation_id TEXT NOT NULL,
                message_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
                metadata_json TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, conversation_id, message_id),
                FOREIGN KEY (user_id, conversation_id)
                    REFERENCES ai_conversations(user_id, conversation_id) ON DELETE CASCADE
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_ai_conversations_user_updated "
            "ON ai_conversations(user_id, updated_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_ai_conversation_messages_order "
            "ON ai_conversation_messages(user_id, conversation_id, created_at, message_id)"
        )
        connection.commit()
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def save_turn(self, user_id: str, user_message: str, response: AIChatResponse) -> None:
        if not user_id:
            raise ValueError("user_id is required to persist a conversation")
        now = self._now()
        assistant_at = now + timedelta(microseconds=1)
        title = " ".join(user_message.split())[:100] or "New conversation"
        assistant_metadata = response.model_dump_json()
        user_message_id = f"usr-{response.message_id}"
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.begin() as pg_connection:
                    pg_connection.execute(
                        text("""INSERT INTO finex.ai_conversations
                            (user_id, conversation_id, title, created_at, updated_at)
                            VALUES (:user_id, :conversation_id, :title, :now, :now)
                            ON CONFLICT (user_id, conversation_id) DO NOTHING"""),
                        {
                            "user_id": user_id,
                            "conversation_id": response.conversation_id,
                            "title": title,
                            "now": now,
                        },
                    )
                    pg_connection.execute(
                        text("""INSERT INTO finex.ai_conversation_messages
                            (user_id, conversation_id, message_id, role, content,
                             metadata_json, created_at)
                            VALUES (:user_id, :conversation_id, :message_id, 'user',
                                    :content, '{}', :user_now),
                                   (:user_id, :conversation_id, :assistant_id,
                                    'assistant', :answer, :metadata, :assistant_now)"""),
                        {
                            "user_id": user_id,
                            "conversation_id": response.conversation_id,
                            "message_id": user_message_id,
                            "content": user_message,
                            "assistant_id": response.message_id,
                            "answer": response.answer_text,
                            "metadata": assistant_metadata,
                            "user_now": now,
                            "assistant_now": assistant_at,
                        },
                    )
                    pg_connection.execute(
                        text("""UPDATE finex.ai_conversations SET updated_at=:now
                            WHERE user_id=:user_id AND conversation_id=:conversation_id"""),
                        {
                            "user_id": user_id,
                            "conversation_id": response.conversation_id,
                            "now": assistant_at,
                        },
                    )
            finally:
                engine.dispose()
            return
        with self._connection() as sqlite_connection, sqlite_connection:
            now_iso = now.isoformat()
            assistant_at_iso = assistant_at.isoformat()
            sqlite_connection.execute(
                "INSERT OR IGNORE INTO ai_conversations VALUES (?, ?, ?, ?, ?)",
                (user_id, response.conversation_id, title, now_iso, now_iso),
            )
            sqlite_connection.executemany(
                """INSERT INTO ai_conversation_messages
                   (user_id, conversation_id, message_id, role, content, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        user_id,
                        response.conversation_id,
                        user_message_id,
                        "user",
                        user_message,
                        "{}",
                        now_iso,
                    ),
                    (
                        user_id,
                        response.conversation_id,
                        response.message_id,
                        "assistant",
                        response.answer_text,
                        assistant_metadata,
                        assistant_at_iso,
                    ),
                ],
            )
            sqlite_connection.execute(
                "UPDATE ai_conversations SET updated_at=? WHERE user_id=? AND conversation_id=?",
                (assistant_at_iso, user_id, response.conversation_id),
            )

    def list_conversations(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as connection:
                    rows = (
                        connection.execute(
                            text("""SELECT c.conversation_id, c.title,
                            c.created_at, c.updated_at, count(m.message_id) AS message_count
                        FROM finex.ai_conversations c LEFT JOIN finex.ai_conversation_messages m
                          ON m.user_id=c.user_id AND m.conversation_id=c.conversation_id
                        WHERE c.user_id=:user_id GROUP BY c.user_id, c.conversation_id
                        ORDER BY c.updated_at DESC, c.conversation_id LIMIT :limit"""),
                            {"user_id": user_id, "limit": limit},
                        )
                        .mappings()
                        .all()
                    )
                    return [self._summary(dict(row)) for row in rows]
            finally:
                engine.dispose()
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT c.conversation_id, c.title, c.created_at,
                    c.updated_at, count(m.message_id) AS message_count
                FROM ai_conversations c LEFT JOIN ai_conversation_messages m
                  ON m.user_id=c.user_id AND m.conversation_id=c.conversation_id
                WHERE c.user_id=? GROUP BY c.user_id, c.conversation_id
                ORDER BY c.updated_at DESC, c.conversation_id LIMIT ?""",
                (user_id, limit),
            ).fetchall()
        return [self._summary(dict(row)) for row in rows]

    @staticmethod
    def _summary(row: dict[str, Any]) -> dict[str, Any]:
        return {
            **row,
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
            "message_count": int(row["message_count"]),
        }

    def get_conversation(self, user_id: str, conversation_id: str) -> dict[str, Any] | None:
        if self._use_postgres():
            from sqlalchemy import text

            engine = self._postgres_engine()
            try:
                with engine.connect() as connection:
                    conversation = (
                        connection.execute(
                            text("""SELECT conversation_id, title,
                            created_at, updated_at FROM finex.ai_conversations
                        WHERE user_id=:user_id AND conversation_id=:conversation_id"""),
                            {"user_id": user_id, "conversation_id": conversation_id},
                        )
                        .mappings()
                        .first()
                    )
                    if conversation is None:
                        return None
                    messages = (
                        connection.execute(
                            text("""SELECT message_id, role, content,
                            metadata_json, created_at FROM finex.ai_conversation_messages
                        WHERE user_id=:user_id AND conversation_id=:conversation_id
                        ORDER BY created_at, message_id"""),
                            {"user_id": user_id, "conversation_id": conversation_id},
                        )
                        .mappings()
                        .all()
                    )
                    return self._conversation(dict(conversation), [dict(row) for row in messages])
            finally:
                engine.dispose()
        with self._connection() as connection:
            conversation = connection.execute(
                """SELECT conversation_id, title, created_at, updated_at
                FROM ai_conversations WHERE user_id=? AND conversation_id=?""",
                (user_id, conversation_id),
            ).fetchone()
            if conversation is None:
                return None
            messages = connection.execute(
                """SELECT message_id, role, content, metadata_json, created_at
                FROM ai_conversation_messages WHERE user_id=? AND conversation_id=?
                ORDER BY created_at, message_id""",
                (user_id, conversation_id),
            ).fetchall()
        return self._conversation(dict(conversation), [dict(row) for row in messages])

    @classmethod
    def _conversation(
        cls, conversation: dict[str, Any], messages: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            **cls._summary({**conversation, "message_count": len(messages)}),
            "messages": [
                {
                    "message_id": row["message_id"],
                    "role": row["role"],
                    "content": row["content"],
                    "metadata": json.loads(row["metadata_json"]),
                    "created_at": str(row["created_at"]),
                }
                for row in messages
            ],
        }


ai_conversation_repository = AIConversationRepository()
