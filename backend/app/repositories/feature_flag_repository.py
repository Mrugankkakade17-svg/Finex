"""Authoritative repository for operational feature flags backed by shared storage.

Supports PostgreSQL shared read-through storage across independent worker and job processes,
with SQLite and in-memory fallbacks for isolated local environments.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional

from app.config.settings import get_settings
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.schemas.sprint7_ops_hardening import FeatureFlagStatus

logger = logging.getLogger(__name__)

DEFAULT_FLAGS: Dict[str, FeatureFlagStatus] = {
    "FEATURE_AI_ASSISTANT": FeatureFlagStatus(
        flag_key="FEATURE_AI_ASSISTANT",
        description="Enable Grounded RAG conversational learning assistant",
        enabled=True,
        owner="P6-AI-QA",
        safe_fallback="Show static curriculum directory if disabled",
    ),
    "FEATURE_PAPER_TRADING": FeatureFlagStatus(
        flag_key="FEATURE_PAPER_TRADING",
        description="Simulated order placement and virtual balance ledger",
        enabled=True,
        owner="P2-API-Identity",
        safe_fallback="Show read-only simulated holdings if disabled",
    ),
    "FEATURE_SPENDING_IMPORT": FeatureFlagStatus(
        flag_key="FEATURE_SPENDING_IMPORT",
        description="CSV upload for monthly spending categorization",
        enabled=True,
        owner="P3-Data-Quality",
        safe_fallback="Manual transaction input only",
    ),
    "FEATURE_PROVIDER_OLLAMA": FeatureFlagStatus(
        flag_key="FEATURE_PROVIDER_OLLAMA",
        description="Local Ollama LLM provider (Primary tier)",
        enabled=True,
        owner="P6-AI-Cascade",
        safe_fallback="Cascade to Google Gemini hosted provider",
    ),
    "FEATURE_PROVIDER_GEMINI": FeatureFlagStatus(
        flag_key="FEATURE_PROVIDER_GEMINI",
        description="Google Gemini hosted LLM provider (Hosted tier 1)",
        enabled=True,
        owner="P6-AI-Cascade",
        safe_fallback="Cascade to Groq hosted provider",
    ),
    "FEATURE_PROVIDER_GROQ": FeatureFlagStatus(
        flag_key="FEATURE_PROVIDER_GROQ",
        description="Groq hosted LLM provider (Hosted tier 2)",
        enabled=True,
        owner="P6-AI-Cascade",
        safe_fallback="Cascade to Cloudflare Workers AI provider",
    ),
    "FEATURE_PROVIDER_CLOUDFLARE": FeatureFlagStatus(
        flag_key="FEATURE_PROVIDER_CLOUDFLARE",
        description="Cloudflare Workers AI LLM provider (Hosted tier 3)",
        enabled=True,
        owner="P6-AI-Cascade",
        safe_fallback="Cascade to offline deterministic fallback",
    ),
    "FEATURE_PROVIDER_DETERMINISTIC": FeatureFlagStatus(
        flag_key="FEATURE_PROVIDER_DETERMINISTIC",
        description="Offline deterministic fallback provider (Final tier)",
        enabled=True,
        owner="P6-AI-Cascade",
        safe_fallback="Clean unavailable response",
    ),
    "FEATURE_JOB_EMBED_CORPUS": FeatureFlagStatus(
        flag_key="FEATURE_JOB_EMBED_CORPUS",
        description="Corpus chunking and vector embedding background job",
        enabled=True,
        owner="P5-Search-RAG",
        safe_fallback="Skip job execution safely with zero side effects",
    ),
    "FEATURE_JOB_SNAPSHOT_PORTFOLIOS": FeatureFlagStatus(
        flag_key="FEATURE_JOB_SNAPSHOT_PORTFOLIOS",
        description="Daily portfolio valuation and asset allocation snapshots job",
        enabled=True,
        owner="P2-Portfolio-Ledger",
        safe_fallback="Skip job execution safely with zero side effects",
    ),
}


class FeatureFlagRepository:
    """Shared repository for reading and mutating operational feature flags.

    Guarantees cross-process consistency:
    - Reads query shared storage at execution time.
    - Mutating a flag updates shared storage before reporting success.
    - Process startup and restarts seed missing defaults via `ON CONFLICT DO NOTHING`,
      never overwriting already-persisted admin decisions.
    """

    def __init__(
        self,
        database_url: Optional[str] = None,
        db_path: Optional[Path | str] = None,
        force_mode: Optional[str] = None,
    ) -> None:
        self._lock = threading.RLock()
        self._database_url = database_url
        self._db_path = Path(db_path) if db_path is not None else None
        self._force_mode = force_mode
        self._memory_flags: Dict[str, FeatureFlagStatus] = {
            k: v.model_copy() for k, v in DEFAULT_FLAGS.items()
        }
        self._initialized = False

    def _resolve_mode(self) -> str:
        if self._force_mode:
            return self._force_mode
        if self._db_path is not None or os.getenv("LOCAL_DB_PATH"):
            return "sqlite"
        persistence = os.getenv("APP_PERSISTENCE", "").strip().lower()
        url = self._get_postgres_url()
        if persistence == "postgresql" and url:
            return "postgresql"
        try:
            settings = get_settings()
            if settings.app_persistence == "postgresql" and (settings.app_database_url or url):
                return "postgresql"
        except Exception:
            pass
        if url and persistence != "sqlite":
            return "postgresql"
        return "memory"

    def _get_postgres_url(self) -> str:
        if self._database_url:
            return self._database_url
        try:
            settings_url = get_settings().app_database_url
        except Exception:
            settings_url = ""
        return settings_url or os.getenv("DATABASE_URL") or os.getenv("APP_DATABASE_URL") or ""

    def _get_sqlite_path(self) -> Path:
        if self._db_path is not None:
            return self._db_path
        env_path = os.getenv("LOCAL_DB_PATH")
        if env_path:
            return Path(env_path)
        try:
            return Path(get_settings().local_db_path)
        except Exception:
            return Path("./var/local_store.db")

    @contextmanager
    def _connect_sqlite(self) -> Iterator[sqlite3.Connection]:
        path = self._get_sqlite_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=15.0, check_same_thread=False)
        try:
            conn.execute("PRAGMA busy_timeout = 15000;")
            yield conn
        finally:
            conn.close()

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            mode = self._resolve_mode()
            if mode == "postgresql":
                self._init_postgres()
            elif mode == "sqlite":
                self._init_sqlite()
            self._initialized = True

    def _init_postgres(self) -> None:
        url = self._get_postgres_url()
        if not url:
            return
        try:
            import psycopg

            dsn = postgres_dsn(url)
            with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("CREATE SCHEMA IF NOT EXISTS finex;")
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS finex.operational_feature_flags (
                            flag_key VARCHAR(100) PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT TRUE,
                            description TEXT NOT NULL,
                            owner VARCHAR(100) NOT NULL,
                            safe_fallback TEXT NOT NULL,
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                            updated_by VARCHAR(100) NOT NULL DEFAULT 'system'
                        );
                        """
                    )
                    for col_stmt in (
                        (
                            "ALTER TABLE finex.operational_feature_flags "
                            "ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT '';"
                        ),
                        (
                            "ALTER TABLE finex.operational_feature_flags "
                            "ADD COLUMN IF NOT EXISTS owner VARCHAR(100) NOT NULL DEFAULT 'system';"
                        ),
                        (
                            "ALTER TABLE finex.operational_feature_flags "
                            "ADD COLUMN IF NOT EXISTS safe_fallback TEXT NOT NULL DEFAULT '';"
                        ),
                        (
                            "ALTER TABLE finex.operational_feature_flags "
                            "ADD COLUMN IF NOT EXISTS updated_at "
                            "TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;"
                        ),
                        (
                            "ALTER TABLE finex.operational_feature_flags "
                            "ADD COLUMN IF NOT EXISTS updated_by "
                            "VARCHAR(100) NOT NULL DEFAULT 'system';"
                        ),
                    ):
                        cur.execute(col_stmt)
                    for flag in DEFAULT_FLAGS.values():
                        cur.execute(
                            """
                            INSERT INTO finex.operational_feature_flags (
                                flag_key, enabled, description, owner,
                                safe_fallback, updated_at, updated_by
                            )
                            VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP, 'system')
                            ON CONFLICT (flag_key) DO NOTHING;
                            """,
                            (
                                flag.flag_key,
                                flag.enabled,
                                flag.description,
                                flag.owner,
                                flag.safe_fallback,
                            ),
                        )
        except Exception as exc:
            logger.warning("Could not initialize PostgreSQL operational_feature_flags: %s", exc)

    def _init_sqlite(self) -> None:
        try:
            with self._connect_sqlite() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS operational_feature_flags (
                        flag_key TEXT PRIMARY KEY,
                        enabled INTEGER NOT NULL DEFAULT 1,
                        description TEXT NOT NULL,
                        owner TEXT NOT NULL,
                        safe_fallback TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        updated_by TEXT NOT NULL DEFAULT 'system'
                    );
                    """
                )
                for flag in DEFAULT_FLAGS.values():
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO operational_feature_flags (
                            flag_key, enabled, description, owner,
                            safe_fallback, updated_at, updated_by
                        )
                        VALUES (?, ?, ?, ?, ?, datetime('now'), 'system');
                        """,
                        (
                            flag.flag_key,
                            1 if flag.enabled else 0,
                            flag.description,
                            flag.owner,
                            flag.safe_fallback,
                        ),
                    )
                conn.commit()
        except Exception as exc:
            logger.warning("Could not initialize SQLite operational_feature_flags: %s", exc)

    def is_flag_enabled(self, flag_key: str, default: bool = True) -> bool:
        """Dynamically evaluate operational feature flag at execution time from shared storage."""
        self._ensure_initialized()
        mode = self._resolve_mode()

        if mode == "postgresql":
            url = self._get_postgres_url()
            if url:
                try:
                    import psycopg
                    from psycopg.rows import dict_row

                    dsn = postgres_dsn(url)
                    with psycopg.connect(
                        dsn, connect_timeout=5, autocommit=True, row_factory=dict_row
                    ) as conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                """
                                SELECT enabled FROM finex.operational_feature_flags
                                WHERE flag_key = %s;
                                """,
                                (flag_key,),
                            )
                            row = cur.fetchone()
                            if row is not None:
                                return bool(row["enabled"])
                            return default
                except Exception as exc:
                    logger.error(
                        "Database query for feature flag '%s' failed: %s. Using memory fallback.",
                        flag_key,
                        exc,
                    )

        elif mode == "sqlite":
            try:
                path = self._get_sqlite_path()
                if path.exists():
                    with self._connect_sqlite() as sqlite_conn:
                        sqlite_cur = sqlite_conn.cursor()
                        sqlite_cur.execute(
                            "SELECT enabled FROM operational_feature_flags WHERE flag_key = ?;",
                            (flag_key,),
                        )
                        sqlite_row = sqlite_cur.fetchone()
                        if sqlite_row is not None:
                            return bool(sqlite_row[0])
                        return default
            except Exception as exc:
                logger.error(
                    "SQLite query for feature flag '%s' failed: %s. Using memory fallback.",
                    flag_key,
                    exc,
                )

        with self._lock:
            flag = self._memory_flags.get(flag_key)
            if flag is None:
                return default
            return flag.enabled

    def set_flag(
        self, flag_key: str, enabled: bool, updated_by: str = "admin"
    ) -> FeatureFlagStatus:
        """Mutate operational feature flag in shared storage before returning."""
        self._ensure_initialized()
        mode = self._resolve_mode()

        if mode == "postgresql":
            url = self._get_postgres_url()
            if url:
                import psycopg
                from psycopg.rows import dict_row

                dsn = postgres_dsn(url)
                with psycopg.connect(
                    dsn, connect_timeout=5, autocommit=True, row_factory=dict_row
                ) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE finex.operational_feature_flags
                            SET enabled = %s, updated_at = CURRENT_TIMESTAMP, updated_by = %s
                            WHERE flag_key = %s
                            RETURNING flag_key, description, enabled, owner, safe_fallback;
                            """,
                            (enabled, updated_by, flag_key),
                        )
                        row = cur.fetchone()
                        if row is None:
                            raise KeyError(f"Feature flag '{flag_key}' not found.")
                        status = FeatureFlagStatus(
                            flag_key=row["flag_key"],
                            description=row["description"],
                            enabled=bool(row["enabled"]),
                            owner=row["owner"],
                            safe_fallback=row["safe_fallback"],
                        )
                        with self._lock:
                            self._memory_flags[flag_key] = status.model_copy()
                        logger.info(
                            "Feature flag '%s' updated in PostgreSQL to enabled=%s by %s",
                            flag_key,
                            enabled,
                            updated_by,
                        )
                        return status

        elif mode == "sqlite":
            with self._connect_sqlite() as sqlite_conn:
                sqlite_cur = sqlite_conn.cursor()
                sqlite_cur.execute(
                    """
                    SELECT flag_key, description, owner, safe_fallback
                    FROM operational_feature_flags WHERE flag_key = ?;
                    """,
                    (flag_key,),
                )
                sqlite_row = sqlite_cur.fetchone()
                if sqlite_row is None:
                    raise KeyError(f"Feature flag '{flag_key}' not found.")
                sqlite_cur.execute(
                    """
                    UPDATE operational_feature_flags
                    SET enabled = ?, updated_at = datetime('now'), updated_by = ?
                    WHERE flag_key = ?;
                    """,
                    (1 if enabled else 0, updated_by, flag_key),
                )
                sqlite_conn.commit()
                status = FeatureFlagStatus(
                    flag_key=sqlite_row[0],
                    description=sqlite_row[1],
                    enabled=enabled,
                    owner=sqlite_row[2],
                    safe_fallback=sqlite_row[3],
                )
                with self._lock:
                    self._memory_flags[flag_key] = status.model_copy()
                logger.info(
                    "Feature flag '%s' updated in SQLite to enabled=%s by %s",
                    flag_key,
                    enabled,
                    updated_by,
                )
                return status

        with self._lock:
            if flag_key not in self._memory_flags:
                raise KeyError(f"Feature flag '{flag_key}' not found.")
            self._memory_flags[flag_key].enabled = enabled
            logger.info("Feature flag '%s' updated in memory to enabled=%s", flag_key, enabled)
            return self._memory_flags[flag_key].model_copy()

    def list_flags(self) -> List[FeatureFlagStatus]:
        """List all operational feature flags from shared storage."""
        self._ensure_initialized()
        mode = self._resolve_mode()

        if mode == "postgresql":
            url = self._get_postgres_url()
            if url:
                try:
                    import psycopg
                    from psycopg.rows import dict_row

                    dsn = postgres_dsn(url)
                    with psycopg.connect(
                        dsn, connect_timeout=5, autocommit=True, row_factory=dict_row
                    ) as conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                """
                                SELECT flag_key, description, enabled, owner, safe_fallback
                                FROM finex.operational_feature_flags
                                ORDER BY flag_key;
                                """
                            )
                            rows = cur.fetchall()
                            if rows:
                                return [
                                    FeatureFlagStatus(
                                        flag_key=r["flag_key"],
                                        description=r["description"],
                                        enabled=bool(r["enabled"]),
                                        owner=r["owner"],
                                        safe_fallback=r["safe_fallback"],
                                    )
                                    for r in rows
                                ]
                except Exception as exc:
                    logger.warning("Failed to list flags from PostgreSQL: %s", exc)

        elif mode == "sqlite":
            try:
                path = self._get_sqlite_path()
                if path.exists():
                    with self._connect_sqlite() as sqlite_conn:
                        sqlite_cur = sqlite_conn.cursor()
                        sqlite_cur.execute(
                            """
                            SELECT flag_key, description, enabled, owner, safe_fallback
                            FROM operational_feature_flags
                            ORDER BY flag_key;
                            """
                        )
                        sqlite_rows = sqlite_cur.fetchall()
                        if sqlite_rows:
                            return [
                                FeatureFlagStatus(
                                    flag_key=r[0],
                                    description=r[1],
                                    enabled=bool(r[2]),
                                    owner=r[3],
                                    safe_fallback=r[4],
                                )
                                for r in sqlite_rows
                            ]
            except Exception as exc:
                logger.warning("Failed to list flags from SQLite: %s", exc)

        with self._lock:
            return [f.model_copy() for f in self._memory_flags.values()]

    def reset_flags_to_default(self) -> None:
        """Reset all flags to their default enabled state."""
        self._ensure_initialized()
        mode = self._resolve_mode()

        if mode == "postgresql":
            url = self._get_postgres_url()
            if url:
                try:
                    import psycopg

                    dsn = postgres_dsn(url)
                    with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                """
                                UPDATE finex.operational_feature_flags
                                SET enabled = TRUE, updated_at = CURRENT_TIMESTAMP,
                                    updated_by = 'reset';
                                """
                            )
                except Exception as exc:
                    logger.warning("Failed to reset flags in PostgreSQL: %s", exc)

        elif mode == "sqlite":
            try:
                path = self._get_sqlite_path()
                if path.exists():
                    with self._connect_sqlite() as conn:
                        conn.execute(
                            """
                            UPDATE operational_feature_flags
                            SET enabled = 1, updated_at = datetime('now'), updated_by = 'reset';
                            """
                        )
                        conn.commit()
            except Exception as exc:
                logger.warning("Failed to reset flags in SQLite: %s", exc)

        with self._lock:
            self._memory_flags.clear()
            for k, v in DEFAULT_FLAGS.items():
                self._memory_flags[k] = v.model_copy()


_feature_flag_repo = FeatureFlagRepository()


def get_feature_flag_repository() -> FeatureFlagRepository:
    return _feature_flag_repo


def is_flag_enabled(flag_key: str, default: bool = True) -> bool:
    """Dynamic evaluation of operational feature flag at execution time from shared storage."""
    return get_feature_flag_repository().is_flag_enabled(flag_key, default)


def set_flag(flag_key: str, enabled: bool, updated_by: str = "admin") -> FeatureFlagStatus:
    """Mutation of an operational feature flag persisted in shared storage."""
    return get_feature_flag_repository().set_flag(flag_key, enabled, updated_by=updated_by)


def reset_flags_to_default() -> None:
    """Reset all feature flags to default states (for testing cleanup)."""
    get_feature_flag_repository().reset_flags_to_default()
