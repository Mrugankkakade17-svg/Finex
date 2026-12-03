"""Authoritative privacy export and erasure registry."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from app.config.settings import get_settings


@dataclass(frozen=True, slots=True)
class PrivacyTable:
    name: str
    schema: str | None = None

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name


USER_TABLES: tuple[PrivacyTable, ...] = (
    # Core identity and profiles
    PrivacyTable("users", "finex"),
    PrivacyTable("user_profiles", "finex"),
    # Portfolios and assessments
    PrivacyTable("portfolios", "finex"),
    PrivacyTable("portfolio_holdings", "finex"),
    PrivacyTable("portfolio_daily_snapshots", "finex"),
    PrivacyTable("risk_assessments"),
    PrivacyTable("risk_assessment_answers"),
    # Goals and spending
    PrivacyTable("goal_contributions", "finex"),
    PrivacyTable("goal_projections", "finex"),
    PrivacyTable("goals", "finex"),
    PrivacyTable("spending_transactions", "finex"),
    PrivacyTable("spending_imports", "finex"),
    # Alerts and privacy
    PrivacyTable("alert_rules", "finex"),
    PrivacyTable("alert_preferences", "finex"),
    PrivacyTable("alerts", "finex"),
    PrivacyTable("alert_events", "finex"),
    PrivacyTable("privacy_requests", "finex"),
    PrivacyTable("consent_audit", "finex"),
    PrivacyTable("ai_feedback", "finex"),
    # Keep parents before children because deletion traverses this registry in reverse.
    # Paper trading
    PrivacyTable("paper_accounts", "finex"),
    PrivacyTable("paper_positions", "finex"),
    PrivacyTable("paper_orders", "finex"),
    PrivacyTable("paper_ledger", "finex"),
    # Watchlists
    PrivacyTable("watchlist_items", "finex"),
    PrivacyTable("watchlists", "finex"),
    # Simulations and retirement
    PrivacyTable("simulation_runs", "finex"),
    PrivacyTable("retirement_plans", "finex"),
    # AI conversations
    PrivacyTable("ai_conversation_messages", "finex"),
    PrivacyTable("ai_conversations", "finex"),
    # Learning
    PrivacyTable("learning_quiz_attempts", "finex"),
    PrivacyTable("learning_lesson_progress", "finex"),
    # Fraud
    PrivacyTable("fraud_feedback", "finex"),
    PrivacyTable("fraud_checks", "finex"),
    # Existing local flows
    PrivacyTable("local_manual_holdings", "finex"),
    PrivacyTable("local_manual_portfolios", "finex"),
    PrivacyTable("local_watchlist_items", "finex"),
    PrivacyTable("local_watchlists", "finex"),
    PrivacyTable("local_paper_ledger", "finex"),
    PrivacyTable("local_paper_accounts", "finex"),
    PrivacyTable("local_risk_assessments", "finex"),
    PrivacyTable("local_risk_drafts", "finex"),
    PrivacyTable("local_consent_events", "finex"),
    PrivacyTable("local_onboarding", "finex"),
    PrivacyTable("local_sessions", "finex"),
    PrivacyTable("local_users", "finex"),
)

# Credential verifiers are not portable profile data and must never be included
# in a user-facing export bundle.
_EXCLUDED_EXPORT_COLUMNS = frozenset({"password_hash", "hashed_password"})


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return str(value)


def _exportable_row(row: Any) -> dict[str, Any]:
    return {
        key: _json_safe(value)
        for key, value in row.items()
        if key.lower() not in _EXCLUDED_EXPORT_COLUMNS
    }


def discover_migration_user_tables(migrations_dir: str | Path) -> set[str]:
    """Find every migration table that declares a direct user_id column."""
    directory = Path(migrations_dir)
    discovered: set[str] = set()
    create_table_pattern = re.compile(
        r'op\.create_table\(\s*["\']([A-Za-z_][A-Za-z0-9_]*)["\']',
        re.MULTILINE,
    )
    raw_table_pattern = re.compile(
        r"CREATE TABLE(?: IF NOT EXISTS)?\s+(?:finex\.)?"
        r"([A-Za-z_][A-Za-z0-9_]*)\s*\((.*?)\)",
        re.IGNORECASE | re.DOTALL,
    )

    for path in sorted(directory.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        matches = list(create_table_pattern.finditer(source))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
            block = source[match.start() : end]
            if re.search(r'sa\.Column\(\s*["\']user_id["\']', block):
                discovered.add(match.group(1))
        for raw_match in raw_table_pattern.finditer(source):
            block = raw_match.group(2)
            if re.search(r"\buser_id\b", block, re.IGNORECASE):
                discovered.add(raw_match.group(1).lower())
    return discovered


class PrivacyRegistry:
    """Export and hard-delete principal-owned rows in SQLite or PostgreSQL."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def _postgres_engine(self) -> Engine:
        url = self.settings.app_database_url
        if not url:
            raise RuntimeError("PostgreSQL privacy operations require APP_DATABASE_URL")
        sync_url = url.replace("postgresql+asyncpg://", "postgresql+psycopg://")
        return create_engine(sync_url)

    @property
    def _use_postgres(self) -> bool:
        return self.settings.app_persistence == "postgresql" and bool(
            self.settings.app_database_url
        )

    def export_user_data(self, user_id: str) -> dict[str, Any]:
        if not user_id:
            raise ValueError("user_id is required")
        if self._use_postgres:
            return self._export_postgres(user_id)
        return self._export_sqlite(user_id)

    def delete_user_data(self, user_id: str) -> int:
        if not user_id:
            raise ValueError("user_id is required")
        if self._use_postgres:
            return self._delete_postgres(user_id)
        return self._delete_sqlite(user_id)

    def verify_registry_against_migrations(self, migrations_dir: str | Path) -> set[str]:
        migration_tables = discover_migration_user_tables(migrations_dir)
        registered = {table.name for table in USER_TABLES}
        unregistered = migration_tables - registered
        if unregistered:
            raise RuntimeError(
                "User tables missing from privacy registry: " + ", ".join(sorted(unregistered))
            )
        return migration_tables

    def _export_postgres(self, user_id: str) -> dict[str, Any]:
        engine = self._postgres_engine()
        bundle: dict[str, Any] = {}
        try:
            inspector = inspect(engine)
            with engine.connect() as connection:
                for table in USER_TABLES:
                    if not inspector.has_table(table.name, schema=table.schema):
                        continue
                    columns = {
                        column["name"]
                        for column in inspector.get_columns(table.name, schema=table.schema)
                    }
                    if "user_id" not in columns:
                        continue
                    rows = (
                        connection.execute(
                            text(
                                f'SELECT * FROM "{table.schema or "public"}"'
                                f'."{table.name}" WHERE "user_id" = :user_id'
                            ),
                            {"user_id": user_id},
                        )
                        .mappings()
                        .all()
                    )
                    if rows:
                        bundle[table.qualified_name] = [_exportable_row(row) for row in rows]
        finally:
            engine.dispose()
        return bundle

    def _export_sqlite(self, user_id: str) -> dict[str, Any]:
        db_path = Path(self.settings.local_db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        bundle: dict[str, Any] = {}
        with sqlite3.connect(str(db_path), check_same_thread=False) as connection:
            connection.row_factory = sqlite3.Row
            names = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            for table in USER_TABLES:
                if table.name not in names:
                    continue
                columns = {
                    row["name"]
                    for row in connection.execute(f'PRAGMA table_info("{table.name}")').fetchall()
                }
                if "user_id" not in columns:
                    continue
                rows = connection.execute(
                    f'SELECT * FROM "{table.name}" WHERE "user_id" = ?',
                    (user_id,),
                ).fetchall()
                if rows:
                    bundle[table.name] = [_exportable_row(dict(row)) for row in rows]
        return bundle

    def _delete_postgres(self, user_id: str) -> int:
        engine = self._postgres_engine()
        deleted = 0
        try:
            inspector = inspect(engine)
            with engine.begin() as connection:
                for table in reversed(USER_TABLES):
                    if not inspector.has_table(table.name, schema=table.schema):
                        continue
                    columns = {
                        column["name"]
                        for column in inspector.get_columns(table.name, schema=table.schema)
                    }
                    if "user_id" not in columns:
                        continue
                    if table.qualified_name == "finex.paper_ledger":
                        connection.execute(
                            text(
                                "ALTER TABLE finex.paper_ledger "
                                "DISABLE TRIGGER trg_paper_ledger_append_only"
                            )
                        )
                    result = connection.execute(
                        text(
                            f'DELETE FROM "{table.schema or "public"}"'
                            f'."{table.name}" WHERE "user_id" = :user_id'
                        ),
                        {"user_id": user_id},
                    )
                    deleted += result.rowcount or 0
                    if table.qualified_name == "finex.paper_ledger":
                        connection.execute(
                            text(
                                "ALTER TABLE finex.paper_ledger "
                                "ENABLE TRIGGER trg_paper_ledger_append_only"
                            )
                        )
        finally:
            engine.dispose()
        return deleted

    def _delete_sqlite(self, user_id: str) -> int:
        db_path = Path(self.settings.local_db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        deleted = 0
        with sqlite3.connect(str(db_path), check_same_thread=False) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=OFF")
            names = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            try:
                for table in reversed(USER_TABLES):
                    if table.name not in names:
                        continue
                    columns = {
                        row["name"]
                        for row in connection.execute(
                            f'PRAGMA table_info("{table.name}")'
                        ).fetchall()
                    }
                    if "user_id" not in columns:
                        continue
                    trigger_rows = connection.execute(
                        "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?",
                        (table.name,),
                    ).fetchall()
                    for trigger in trigger_rows:
                        connection.execute(f'DROP TRIGGER "{trigger["name"]}"')
                    cursor = connection.execute(
                        f'DELETE FROM "{table.name}" WHERE "user_id" = ?',
                        (user_id,),
                    )
                    deleted += cursor.rowcount
                    for trigger in trigger_rows:
                        if trigger["sql"]:
                            connection.execute(trigger["sql"])
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.execute("PRAGMA foreign_keys=ON")
        return deleted


privacy_registry = PrivacyRegistry()
