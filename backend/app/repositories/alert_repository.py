"""Persistent, principal-scoped smart alert and notification repository."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.config.settings import get_settings
from app.schemas.sprint6_ai_alerts import (
    AlertEvent,
    AlertRule,
    NotificationItem,
    NotificationPreferences,
)


class AlertRepository:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.settings = get_settings()
        self.db_path = Path(db_path) if db_path is not None else self.settings.local_db_path

    @contextmanager
    def _sqlite_connection(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        self._ensure_sqlite_tables(connection)
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _ensure_sqlite_tables(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS alert_rules (
                user_id TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                rule_name TEXT NOT NULL,
                condition_type TEXT NOT NULL,
                target_symbol_or_goal TEXT NOT NULL,
                comparison_operator TEXT NOT NULL,
                threshold_value REAL NOT NULL,
                cooldown_minutes INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, rule_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                user_id TEXT NOT NULL,
                notification_id TEXT NOT NULL,
                rule_id TEXT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                severity TEXT NOT NULL,
                created_at TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, notification_id)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_alerts_user_created_at ON alerts(user_id, created_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_alerts_user_is_read ON alerts(user_id, is_read)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS alert_preferences (
                user_id TEXT PRIMARY KEY,
                in_app_enabled INTEGER NOT NULL DEFAULT 1,
                push_enabled INTEGER NOT NULL DEFAULT 0,
                email_enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS alert_events (
                user_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                dedupe_key TEXT NOT NULL,
                event_type TEXT NOT NULL CHECK (
                    event_type IN ('price', 'drift', 'goal', 'streak')
                ),
                payload TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, event_id),
                UNIQUE (user_id, dedupe_key),
                FOREIGN KEY (user_id, rule_id)
                    REFERENCES alert_rules(user_id, rule_id) ON DELETE CASCADE
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_alert_events_user_created_at "
            "ON alert_events(user_id, created_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_alert_events_user_rule_created_at "
            "ON alert_events(user_id, rule_id, created_at)"
        )
        connection.commit()

    def _seed_if_empty(self, user_id: str) -> None:
        if not user_id:
            return
        with self._sqlite_connection() as connection:
            rule = connection.execute(
                "SELECT 1 FROM alert_rules WHERE user_id=? LIMIT 1", (user_id,)
            ).fetchone()
            notification = connection.execute(
                "SELECT 1 FROM alerts WHERE user_id=? LIMIT 1", (user_id,)
            ).fetchone()
            with connection:
                if rule is None:
                    connection.execute(
                        """
                        INSERT INTO alert_rules (
                            user_id, rule_id, rule_name, condition_type,
                            target_symbol_or_goal, comparison_operator,
                            threshold_value, cooldown_minutes, is_active, created_at
                        ) VALUES (?, 'rule-001', 'AAPL Price Above 200',
                                  'PRICE_THRESHOLD', 'AAPL', 'GT', 200.0, 60, 1,
                                  '2026-10-01T12:00:00Z')
                        """,
                        (user_id,),
                    )
                if notification is None:
                    now = datetime.now(timezone.utc).isoformat()
                    connection.executemany(
                        """
                        INSERT INTO alerts (
                            user_id, notification_id, rule_id, title, body,
                            severity, created_at, is_read
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            (
                                user_id,
                                "notif-001",
                                "rule-001",
                                "Simulated Price Alert",
                                "AAPL crossed threshold of $195.00 (Current: $195.50).",
                                "INFO",
                                now,
                                0,
                            ),
                            (
                                user_id,
                                "notif-002",
                                None,
                                "Welcome to FinEx Simulation",
                                "Your virtual paper portfolio has been initialized with $50,000.",
                                "INFO",
                                now,
                                1,
                            ),
                        ),
                    )

    def _postgres_seed_if_empty(self, user_id: str) -> None:
        from sqlalchemy import create_engine, text

        engine = create_engine(
            self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
        )
        try:
            with engine.begin() as connection:
                rule_exists = connection.execute(
                    text("SELECT 1 FROM finex.alert_rules WHERE user_id=:user_id LIMIT 1"),
                    {"user_id": user_id},
                ).first()
                if rule_exists is None:
                    connection.execute(
                        text(
                            """
                            INSERT INTO finex.alert_rules (
                                user_id, rule_id, rule_name, condition_type,
                                target_symbol_or_goal, comparison_operator,
                                threshold_value, cooldown_minutes, is_active, created_at
                            ) VALUES (
                                :user_id, 'rule-001', 'AAPL Price Above 200',
                                'PRICE_THRESHOLD', 'AAPL', 'GT', 200.0, 60, true,
                                '2026-10-01T12:00:00Z'
                            )
                            """
                        ),
                        {"user_id": user_id},
                    )

                notification_exists = connection.execute(
                    text("SELECT 1 FROM finex.alerts WHERE user_id=:user_id LIMIT 1"),
                    {"user_id": user_id},
                ).first()
                if notification_exists is None:
                    now = datetime.now(timezone.utc).isoformat()
                    for notification_id, rule_id, title, body, is_read in (
                        (
                            "notif-001",
                            "rule-001",
                            "Simulated Price Alert",
                            "AAPL crossed threshold of $195.00 (Current: $195.50).",
                            False,
                        ),
                        (
                            "notif-002",
                            None,
                            "Welcome to FinEx Simulation",
                            "Your virtual paper portfolio has been initialized with $50,000.",
                            True,
                        ),
                    ):
                        connection.execute(
                            text(
                                """
                                INSERT INTO finex.alerts (
                                    user_id, notification_id, rule_id, title, body,
                                    severity, created_at, is_read
                                ) VALUES (
                                    :user_id, :notification_id, :rule_id, :title, :body,
                                    'INFO', :created_at, :is_read
                                )
                                """
                            ),
                            {
                                "user_id": user_id,
                                "notification_id": notification_id,
                                "rule_id": rule_id,
                                "title": title,
                                "body": body,
                                "created_at": now,
                                "is_read": is_read,
                            },
                        )
        finally:
            engine.dispose()

    @staticmethod
    def _rule_from_row(row: sqlite3.Row) -> AlertRule:
        return AlertRule(
            rule_id=row["rule_id"],
            rule_name=row["rule_name"],
            condition_type=row["condition_type"],
            target_symbol_or_goal=row["target_symbol_or_goal"],
            comparison_operator=row["comparison_operator"],
            threshold_value=row["threshold_value"],
            cooldown_minutes=row["cooldown_minutes"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
        )

    def list_rules(self, user_id: str, *, seed_if_empty: bool = True) -> list[AlertRule]:
        if not user_id:
            return []
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            if seed_if_empty:
                self._postgres_seed_if_empty(user_id)
            return self._postgres_list_rules(user_id)
        if seed_if_empty:
            self._seed_if_empty(user_id)
        with self._sqlite_connection() as connection:
            rows = connection.execute(
                "SELECT * FROM alert_rules WHERE user_id=? ORDER BY rule_id",
                (user_id,),
            ).fetchall()
            return [self._rule_from_row(row) for row in rows]

    def _postgres_list_rules(self, user_id: str) -> list[AlertRule]:
        from sqlalchemy import create_engine, text

        engine = create_engine(
            self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
        )
        try:
            with engine.connect() as connection:
                rows = (
                    connection.execute(
                        text(
                            """
                            SELECT * FROM finex.alert_rules
                            WHERE user_id=:user_id ORDER BY rule_id
                            """
                        ),
                        {"user_id": user_id},
                    )
                    .mappings()
                    .all()
                )
                return [
                    AlertRule(
                        rule_id=row["rule_id"],
                        rule_name=row["rule_name"],
                        condition_type=row["condition_type"],
                        target_symbol_or_goal=row["target_symbol_or_goal"],
                        comparison_operator=row["comparison_operator"],
                        threshold_value=row["threshold_value"],
                        cooldown_minutes=row["cooldown_minutes"],
                        is_active=bool(row["is_active"]),
                        created_at=row["created_at"].isoformat(),
                    )
                    for row in rows
                ]
        finally:
            engine.dispose()

    def create_rule(self, user_id: str, rule: AlertRule) -> AlertRule:
        if not user_id:
            raise ValueError("user_id is required")
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            """
                            INSERT INTO finex.alert_rules (
                                user_id, rule_id, rule_name, condition_type,
                                target_symbol_or_goal, comparison_operator,
                                threshold_value, cooldown_minutes, is_active, created_at
                            ) VALUES (
                                :user_id, :rule_id, :rule_name, :condition_type,
                                :target_symbol_or_goal, :comparison_operator,
                                :threshold_value, :cooldown_minutes, :is_active, :created_at
                            )
                            """
                        ),
                        {
                            "user_id": user_id,
                            "rule_id": rule.rule_id,
                            "rule_name": rule.rule_name,
                            "condition_type": rule.condition_type,
                            "target_symbol_or_goal": rule.target_symbol_or_goal,
                            "comparison_operator": rule.comparison_operator,
                            "threshold_value": rule.threshold_value,
                            "cooldown_minutes": rule.cooldown_minutes,
                            "is_active": rule.is_active,
                            "created_at": rule.created_at,
                        },
                    )
            finally:
                engine.dispose()
            return rule

        with self._sqlite_connection() as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO alert_rules (
                        user_id, rule_id, rule_name, condition_type,
                        target_symbol_or_goal, comparison_operator,
                        threshold_value, cooldown_minutes, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        rule.rule_id,
                        rule.rule_name,
                        rule.condition_type,
                        rule.target_symbol_or_goal,
                        rule.comparison_operator,
                        rule.threshold_value,
                        rule.cooldown_minutes,
                        int(rule.is_active),
                        rule.created_at,
                    ),
                )
        return rule

    def delete_rule(self, user_id: str, rule_id: str) -> bool:
        if not user_id or not rule_id:
            return False
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            try:
                with engine.begin() as connection:
                    result = connection.execute(
                        text(
                            """
                            DELETE FROM finex.alert_rules
                            WHERE user_id=:user_id AND rule_id=:rule_id
                            """
                        ),
                        {"user_id": user_id, "rule_id": rule_id},
                    )
                    return result.rowcount > 0
            finally:
                engine.dispose()

        with self._sqlite_connection() as connection:
            with connection:
                cursor = connection.execute(
                    "DELETE FROM alert_rules WHERE user_id=? AND rule_id=?",
                    (user_id, rule_id),
                )
                if cursor.rowcount > 0:
                    connection.execute(
                        "DELETE FROM alerts WHERE user_id=? AND rule_id=?",
                        (user_id, rule_id),
                    )
                    return True
        return False

    def update_rule(
        self, user_id: str, rule_id: str, changes: dict[str, object]
    ) -> AlertRule | None:
        if not user_id or not rule_id or not changes:
            return None
        allowed_fields = {
            "rule_name",
            "condition_type",
            "target_symbol_or_goal",
            "comparison_operator",
            "threshold_value",
            "cooldown_minutes",
            "is_active",
        }
        if not set(changes) <= allowed_fields:
            raise ValueError("Unsupported alert rule field")

        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            assignments = ", ".join(f"{field}=:{field}" for field in changes)
            try:
                with engine.begin() as connection:
                    updated = connection.execute(
                        text(
                            f"UPDATE finex.alert_rules SET {assignments} "
                            "WHERE user_id=:user_id AND rule_id=:rule_id"
                        ),
                        {**changes, "user_id": user_id, "rule_id": rule_id},
                    )
                    if updated.rowcount == 0:
                        return None
                    row = (
                        connection.execute(
                            text(
                                "SELECT * FROM finex.alert_rules "
                                "WHERE user_id=:user_id AND rule_id=:rule_id"
                            ),
                            {"user_id": user_id, "rule_id": rule_id},
                        )
                        .mappings()
                        .first()
                    )
                    if row is None:
                        return None
                    return AlertRule(
                        rule_id=row["rule_id"],
                        rule_name=row["rule_name"],
                        condition_type=row["condition_type"],
                        target_symbol_or_goal=row["target_symbol_or_goal"],
                        comparison_operator=row["comparison_operator"],
                        threshold_value=row["threshold_value"],
                        cooldown_minutes=row["cooldown_minutes"],
                        is_active=bool(row["is_active"]),
                        created_at=row["created_at"].isoformat(),
                    )
            finally:
                engine.dispose()

        with self._sqlite_connection() as connection:
            with connection:
                sqlite_updated = connection.execute(
                    "UPDATE alert_rules SET "
                    + ", ".join(f"{field}=?" for field in changes)
                    + " WHERE user_id=? AND rule_id=?",
                    tuple(changes.values()) + (user_id, rule_id),
                )
                if sqlite_updated.rowcount == 0:
                    return None
            row = connection.execute(
                "SELECT * FROM alert_rules WHERE user_id=? AND rule_id=?",
                (user_id, rule_id),
            ).fetchone()
            return self._rule_from_row(row) if row is not None else None

    @staticmethod
    def _preferences_from_row(row: sqlite3.Row | dict[str, object]) -> NotificationPreferences:
        updated_at = row["updated_at"]
        if isinstance(updated_at, datetime):
            updated_at = updated_at.isoformat()
        return NotificationPreferences(
            in_app_enabled=bool(row["in_app_enabled"]),
            push_enabled=bool(row["push_enabled"]),
            email_enabled=bool(row["email_enabled"]),
            updated_at=str(updated_at),
        )

    def get_preferences(self, user_id: str) -> NotificationPreferences:
        if not user_id:
            raise ValueError("user_id is required")
        now = datetime.now(timezone.utc).isoformat()
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "INSERT INTO finex.alert_preferences (user_id) VALUES (:user_id) "
                            "ON CONFLICT (user_id) DO NOTHING"
                        ),
                        {"user_id": user_id},
                    )
                    row = (
                        connection.execute(
                            text("SELECT * FROM finex.alert_preferences WHERE user_id=:user_id"),
                            {"user_id": user_id},
                        )
                        .mappings()
                        .one()
                    )
                    return self._preferences_from_row(dict(row))
            finally:
                engine.dispose()

        with self._sqlite_connection() as connection:
            with connection:
                connection.execute(
                    "INSERT INTO alert_preferences (user_id, updated_at) VALUES (?, ?) "
                    "ON CONFLICT(user_id) DO NOTHING",
                    (user_id, now),
                )
            row = connection.execute(
                "SELECT * FROM alert_preferences WHERE user_id=?", (user_id,)
            ).fetchone()
            return self._preferences_from_row(row)

    def update_preferences(self, user_id: str, changes: dict[str, bool]) -> NotificationPreferences:
        if not user_id:
            raise ValueError("user_id is required")
        allowed_fields = {"in_app_enabled", "push_enabled", "email_enabled"}
        if not changes or not set(changes) <= allowed_fields:
            raise ValueError("At least one supported notification preference is required")
        now = datetime.now(timezone.utc).isoformat()
        self.get_preferences(user_id)
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            assignments = ", ".join(f"{field}=:{field}" for field in changes)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            f"UPDATE finex.alert_preferences SET {assignments}, "
                            "updated_at=now() WHERE user_id=:user_id"
                        ),
                        {**changes, "user_id": user_id},
                    )
                    row = (
                        connection.execute(
                            text("SELECT * FROM finex.alert_preferences WHERE user_id=:user_id"),
                            {"user_id": user_id},
                        )
                        .mappings()
                        .one()
                    )
                    return self._preferences_from_row(dict(row))
            finally:
                engine.dispose()

        with self._sqlite_connection() as connection:
            with connection:
                connection.execute(
                    "UPDATE alert_preferences SET "
                    + ", ".join(f"{field}=?" for field in changes)
                    + ", updated_at=? WHERE user_id=?",
                    tuple(int(value) for value in changes.values()) + (now, user_id),
                )
        return self.get_preferences(user_id)

    def list_events(
        self, user_id: str, limit: int = 50, rule_id: str | None = None
    ) -> list[AlertEvent]:
        if not user_id:
            return []
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            try:
                with engine.connect() as connection:
                    rows = (
                        connection.execute(
                            text(
                                "SELECT event_id, rule_id, dedupe_key, event_type, payload, "
                                "created_at "
                                "FROM finex.alert_events WHERE user_id=:user_id "
                                "AND (:rule_id IS NULL OR rule_id=:rule_id) "
                                "ORDER BY created_at DESC, event_id DESC LIMIT :limit"
                            ),
                            {"user_id": user_id, "rule_id": rule_id, "limit": limit},
                        )
                        .mappings()
                        .all()
                    )
            finally:
                engine.dispose()
        else:
            with self._sqlite_connection() as connection:
                rows = connection.execute(
                    "SELECT event_id, rule_id, dedupe_key, event_type, payload, created_at "
                    "FROM alert_events WHERE user_id=? AND (? IS NULL OR rule_id=?) "
                    "ORDER BY created_at DESC, event_id DESC LIMIT ?",
                    (user_id, rule_id, rule_id, limit),
                ).fetchall()
        events = []
        for row in rows:
            payload = row["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            created_at = row["created_at"]
            if isinstance(created_at, datetime):
                created_at = created_at.isoformat()
            events.append(
                AlertEvent(
                    event_id=row["event_id"],
                    rule_id=row["rule_id"],
                    dedupe_key=row["dedupe_key"],
                    event_type=row["event_type"],
                    payload=payload,
                    created_at=created_at,
                )
            )
        return events

    def persist_event_once(
        self,
        *,
        user_id: str,
        event_id: str,
        rule_id: str,
        dedupe_key: str,
        event_type: str,
        payload: dict[str, object],
        created_at: datetime,
    ) -> bool:
        """Store a deduplicated event and its in-app notification atomically."""
        if not user_id or not event_id or not rule_id or not dedupe_key:
            raise ValueError("Alert event ownership and identity fields are required")
        event_time = created_at.isoformat()
        notification_title = str(payload.get("rule_name") or f"{event_type.title()} alert")
        target = str(payload.get("target") or payload.get("symbol") or "Alert condition")
        observed = payload.get("observed_value", "threshold met")
        operator = str(payload.get("operator") or "")
        threshold = payload.get("threshold")
        comparison = f" {operator} {threshold}" if operator and threshold is not None else ""
        notification_body = f"{target}: observed {observed}{comparison}."

        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "INSERT INTO finex.alert_preferences (user_id) VALUES (:user_id) "
                            "ON CONFLICT (user_id) DO NOTHING"
                        ),
                        {"user_id": user_id},
                    )
                    preferences = connection.execute(
                        text(
                            "SELECT in_app_enabled FROM finex.alert_preferences "
                            "WHERE user_id=:user_id"
                        ),
                        {"user_id": user_id},
                    ).scalar_one()
                    inserted = connection.execute(
                        text(
                            "INSERT INTO finex.alert_events "
                            "(user_id, event_id, rule_id, dedupe_key, event_type, payload, "
                            "created_at) "
                            "VALUES (:user_id, :event_id, :rule_id, :dedupe_key, :event_type, "
                            "CAST(:payload AS jsonb), :created_at) "
                            "ON CONFLICT (user_id, dedupe_key) DO NOTHING RETURNING event_id"
                        ),
                        {
                            "user_id": user_id,
                            "event_id": event_id,
                            "rule_id": rule_id,
                            "dedupe_key": dedupe_key,
                            "event_type": event_type,
                            "payload": json.dumps(payload, sort_keys=True, separators=(",", ":")),
                            "created_at": created_at,
                        },
                    ).first()
                    if inserted is None:
                        return False
                    if preferences:
                        connection.execute(
                            text(
                                "INSERT INTO finex.alerts "
                                "(user_id, notification_id, rule_id, title, body, severity, "
                                "created_at) "
                                "VALUES (:user_id, :notification_id, :rule_id, :title, :body, "
                                "'WARNING', :created_at)"
                            ),
                            {
                                "user_id": user_id,
                                "notification_id": event_id,
                                "rule_id": rule_id,
                                "title": notification_title,
                                "body": notification_body,
                                "created_at": created_at,
                            },
                        )
                    return True
            finally:
                engine.dispose()

        with self._sqlite_connection() as connection:
            with connection:
                connection.execute(
                    "INSERT INTO alert_preferences (user_id, updated_at) VALUES (?, ?) "
                    "ON CONFLICT(user_id) DO NOTHING",
                    (user_id, event_time),
                )
                preferences = connection.execute(
                    "SELECT in_app_enabled FROM alert_preferences WHERE user_id=?", (user_id,)
                ).fetchone()
                sqlite_inserted = connection.execute(
                    """
                    INSERT INTO alert_events (
                        user_id, event_id, rule_id, dedupe_key, event_type, payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, dedupe_key) DO NOTHING
                    """,
                    (
                        user_id,
                        event_id,
                        rule_id,
                        dedupe_key,
                        event_type,
                        json.dumps(payload, sort_keys=True, separators=(",", ":")),
                        event_time,
                    ),
                )
                if sqlite_inserted.rowcount == 0:
                    return False
                if preferences is not None and bool(preferences["in_app_enabled"]):
                    connection.execute(
                        """
                        INSERT INTO alerts (
                            user_id, notification_id, rule_id, title, body, severity, created_at
                        ) VALUES (?, ?, ?, ?, ?, 'WARNING', ?)
                        """,
                        (
                            user_id,
                            event_id,
                            rule_id,
                            notification_title,
                            notification_body,
                            event_time,
                        ),
                    )
            return True

    def list_notifications(self, user_id: str) -> list[NotificationItem]:
        if not user_id:
            return []
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            self._postgres_seed_if_empty(user_id)
            return self._postgres_list_notifications(user_id)
        self._seed_if_empty(user_id)
        with self._sqlite_connection() as connection:
            rows = connection.execute(
                "SELECT * FROM alerts WHERE user_id=? ORDER BY created_at, notification_id",
                (user_id,),
            ).fetchall()
            return [
                NotificationItem(
                    notification_id=row["notification_id"],
                    rule_id=row["rule_id"],
                    title=row["title"],
                    body=row["body"],
                    severity=row["severity"],
                    created_at=row["created_at"],
                    is_read=bool(row["is_read"]),
                )
                for row in rows
            ]

    def _postgres_list_notifications(self, user_id: str) -> list[NotificationItem]:
        from sqlalchemy import create_engine, text

        engine = create_engine(
            self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
        )
        try:
            with engine.connect() as connection:
                rows = (
                    connection.execute(
                        text(
                            """
                            SELECT * FROM finex.alerts
                            WHERE user_id=:user_id ORDER BY created_at, notification_id
                            """
                        ),
                        {"user_id": user_id},
                    )
                    .mappings()
                    .all()
                )
                return [
                    NotificationItem(
                        notification_id=row["notification_id"],
                        rule_id=row["rule_id"],
                        title=row["title"],
                        body=row["body"],
                        severity=row["severity"],
                        created_at=row["created_at"].isoformat(),
                        is_read=bool(row["is_read"]),
                    )
                    for row in rows
                ]
        finally:
            engine.dispose()

    def mark_read(self, user_id: str, notification_id: str) -> NotificationItem | None:
        if not user_id or not notification_id:
            return None
        if self.settings.app_persistence == "postgresql" and self.settings.app_database_url:
            from sqlalchemy import create_engine, text

            engine = create_engine(
                self.settings.app_database_url.replace("postgresql+asyncpg://", "postgresql://")
            )
            try:
                with engine.begin() as connection:
                    row = (
                        connection.execute(
                            text(
                                """
                                UPDATE finex.alerts
                                SET is_read=true
                                WHERE user_id=:user_id AND notification_id=:notification_id
                                RETURNING *
                                """
                            ),
                            {"user_id": user_id, "notification_id": notification_id},
                        )
                        .mappings()
                        .first()
                    )
                    if row is None:
                        return None
                    return NotificationItem(
                        notification_id=row["notification_id"],
                        rule_id=row["rule_id"],
                        title=row["title"],
                        body=row["body"],
                        severity=row["severity"],
                        created_at=row["created_at"].isoformat(),
                        is_read=bool(row["is_read"]),
                    )
            finally:
                engine.dispose()

        with self._sqlite_connection() as connection:
            with connection:
                cursor = connection.execute(
                    "UPDATE alerts SET is_read=1 WHERE user_id=? AND notification_id=?",
                    (user_id, notification_id),
                )
                if cursor.rowcount == 0:
                    return None
            row = connection.execute(
                "SELECT * FROM alerts WHERE user_id=? AND notification_id=?",
                (user_id, notification_id),
            ).fetchone()
            return NotificationItem(
                notification_id=row["notification_id"],
                rule_id=row["rule_id"],
                title=row["title"],
                body=row["body"],
                severity=row["severity"],
                created_at=row["created_at"],
                is_read=bool(row["is_read"]),
            )


alert_repository = AlertRepository()
