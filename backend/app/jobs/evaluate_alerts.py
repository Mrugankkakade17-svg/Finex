"""Evaluate configured alert rules and persist matching S7 alert events.

Run from ``backend`` with ``python -m app.jobs.evaluate_alerts``. Configure
``ALERT_EVALUATOR_USER_IDS`` as a comma-separated list of user IDs. Feature
facts are obtained through market, portfolio/suitability, and goal services;
the streak source is an optional service adapter because no streak domain
service exists in the current application.

This evaluator job is designed for pure synchronous CLI / scheduled-job execution.
Async feature services (e.g. market, portfolio) are executed via synchronous
event loop runner; calling this evaluator from inside an active asyncio event
loop is not supported and will raise a RuntimeError.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.config.settings import get_settings
from app.repositories.alert_repository import alert_repository
from app.schemas.sprint6_ai_alerts import AlertRule
from app.services.alert_service import AlertEvent, AlertService, AlertSignal

logger = logging.getLogger(__name__)


class DatabaseAlertEventWriter:
    """Persist one-table alert event inserts; uniqueness handles concurrent retries."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def insert_once(self, event: AlertEvent) -> bool:
        payload = json.dumps(dict(event.payload), sort_keys=True, separators=(",", ":"))
        if self.settings.app_persistence == "postgresql":
            if not self.settings.app_database_url:
                raise RuntimeError("APP_DATABASE_URL is required for PostgreSQL alert events")
            import psycopg

            from app.ports.adapters.postgres_local_store import postgres_dsn

            with psycopg.connect(postgres_dsn(self.settings.app_database_url)) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO finex.alert_events
                            (user_id, event_id, dedupe_key, rule_id,
                             event_type, payload, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
                        ON CONFLICT (user_id, dedupe_key) DO NOTHING
                        """,
                        (
                            event.user_id,
                            event.event_id,
                            event.dedupe_key,
                            event.rule_id,
                            event.event_type,
                            payload,
                            event.created_at,
                        ),
                    )
                    return cursor.rowcount == 1

        # Local SQLite mode mirrors only the event table contract for developer runs.
        db_path = self.settings.local_db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(db_path)) as connection:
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
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, event_id),
                    UNIQUE (user_id, dedupe_key)
                )
                """
            )
            sqlite_cursor = connection.execute(
                """
                INSERT OR IGNORE INTO alert_events
                    (user_id, event_id, rule_id, dedupe_key, event_type, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.user_id,
                    event.event_id,
                    event.rule_id,
                    event.dedupe_key,
                    event.event_type,
                    payload,
                    event.created_at.isoformat(),
                ),
            )
            return sqlite_cursor.rowcount == 1

    def get_last_event_time(self, user_id: str, rule_id: str) -> datetime | None:
        """Query the latest event creation timestamp for a user and rule."""
        if self.settings.app_persistence == "postgresql":
            if not self.settings.app_database_url:
                raise RuntimeError("APP_DATABASE_URL is required for PostgreSQL alert events")
            import psycopg

            from app.ports.adapters.postgres_local_store import postgres_dsn

            with psycopg.connect(postgres_dsn(self.settings.app_database_url)) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT created_at FROM finex.alert_events
                        WHERE user_id = %s AND rule_id = %s
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (user_id, rule_id),
                    )
                    row = cursor.fetchone()
                    if row is None or row[0] is None:
                        return None
                    val = row[0]
                    if isinstance(val, str):
                        return datetime.fromisoformat(val).astimezone(timezone.utc)
                    if hasattr(val, "astimezone"):
                        return val.astimezone(timezone.utc)
                    return val

        db_path = self.settings.local_db_path
        if not db_path.exists():
            return None
        with sqlite3.connect(str(db_path)) as connection:
            table_check = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='alert_events'"
            ).fetchone()
            if not table_check:
                return None
            sqlite_cursor = connection.execute(
                """
                SELECT created_at FROM alert_events
                WHERE user_id = ? AND rule_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (user_id, rule_id),
            )
            row = sqlite_cursor.fetchone()
            if row is None or row[0] is None:
                return None
            val = row[0]
            if isinstance(val, str):
                return datetime.fromisoformat(val).astimezone(timezone.utc)
            if hasattr(val, "astimezone"):
                return val.astimezone(timezone.utc)
            return val


def _run_async(awaitable: Any) -> Any:
    """Run existing async feature-service APIs in this synchronous job process."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)
    raise RuntimeError("The alert evaluator job must run outside an active asyncio loop")


def _default_sources() -> dict[str, Any]:
    """Adapt existing feature service calls to normalized signals."""
    from app.schemas.suitability import SuitabilityRebalanceRequest
    from app.services.goal_service import goal_service
    from app.services.market_service import market_service
    from app.services.portfolio_service import portfolio_service
    from app.services.suitability_service import suitability_service

    def price(user_id: str, rule: AlertRule) -> AlertSignal | None:
        del user_id  # Market quote service has no user-owned data.
        quote = _run_async(market_service.get_quote_with_freshness(rule.target_symbol_or_goal))
        if quote.price is None or quote.freshness.value == "UNAVAILABLE" or quote.is_stale:
            return None
        is_pct = rule.condition_type.upper() == "PCT_CHANGE"
        if is_pct:
            if quote.change_pct is None:
                return None
            # quote.change_pct is already expressed in percentage points (e.g. 0.75 for 0.75%).
            value = float(quote.change_pct)
        else:
            value = float(quote.price)
        return AlertSignal(
            value=value,
            payload={
                "symbol": quote.symbol,
                "currency": quote.currency,
                "freshness": quote.freshness.value,
                "as_of": quote.as_of,
            },
            condition_key=(
                f"{quote.symbol}:{rule.condition_type}:"
                f"{rule.comparison_operator}:{rule.threshold_value}"
            ),
        )

    def drift(user_id: str, rule: AlertRule) -> AlertSignal | None:
        portfolios = _run_async(portfolio_service.list_portfolios(user_id))
        selected = [p for p in portfolios if rule.target_symbol_or_goal in {p.portfolio_id, p.name}]
        if not selected:
            selected = portfolios
        observed: list[tuple[str, float]] = []
        for portfolio in selected:
            summary = _run_async(
                portfolio_service.get_portfolio_summary(portfolio.portfolio_id, user_id)
            )
            portfolio_type = getattr(portfolio.portfolio_type, "value", portfolio.portfolio_type)
            category = {
                "CONSERVATIVE": "CONSERVATIVE",
                "GROWTH": "AGGRESSIVE",
                "AGGRESSIVE": "AGGRESSIVE",
            }.get(str(portfolio_type).upper(), "MODERATE")
            result = suitability_service.evaluate_suitability_rebalance(
                request=SuitabilityRebalanceRequest(
                    risk_category=category,
                    portfolio_id=portfolio.portfolio_id,
                    drift_threshold=Decimal("0"),
                ),
                portfolio_summary=summary,
            )
            # max_drift is a fractional proportion (e.g. 0.05 for 5%); multiply by 100
            # so CONCENTRATION_LIMIT rules can compare against percentage points (e.g. 5.0 for 5%).
            observed.append((portfolio.portfolio_id, float(result.max_drift) * 100))
        if not observed:
            return None
        portfolio_id, value = max(observed, key=lambda item: item[1])
        return AlertSignal(
            value=value,
            payload={"portfolio_id": portfolio_id, "max_drift_pct": value},
            condition_key=(
                f"{portfolio_id}:{rule.condition_type}:"
                f"{rule.comparison_operator}:{rule.threshold_value}"
            ),
        )

    def goal(user_id: str, rule: AlertRule) -> AlertSignal | None:
        progress = goal_service.get_goal_progress(user_id, rule.target_symbol_or_goal)
        if progress is None:
            return None
        return AlertSignal(
            value=float(progress.progress_pct),
            triggered=not progress.is_on_track,
            payload={
                "goal_id": progress.goal_id,
                "progress_pct": float(progress.progress_pct),
                "is_on_track": progress.is_on_track,
            },
            condition_key=f"{progress.goal_id}:off-track={not progress.is_on_track}",
        )

    def streak(user_id: str, rule: AlertRule) -> AlertSignal | None:
        try:
            from app.services.streak_service import streak_service  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "A streak_service adapter is required for STREAK alert rules"
            ) from exc
        observed = streak_service.get_streak(user_id, rule.target_symbol_or_goal)
        if observed is None:
            return None
        value = float(getattr(observed, "count", observed))
        payload = (
            observed.model_dump(mode="json")
            if hasattr(observed, "model_dump")
            else {"streak": value}
        )
        return AlertSignal(
            value=value,
            payload=payload,
            condition_key=(
                f"{rule.target_symbol_or_goal}:{rule.condition_type}:"
                f"{rule.comparison_operator}:{rule.threshold_value}"
            ),
        )

    return {"price": price, "drift": drift, "goal": goal, "streak": streak}


def run_alert_evaluation(
    *,
    user_ids: list[str],
    sources: dict[str, Any] | None = None,
    event_writer: Any | None = None,
    rules_provider: Any | None = None,
) -> dict[str, int]:
    """Evaluate each requested user's rules; each source failure is isolated per user.

    This function is intended for pure synchronous CLI or scheduled-job execution.
    Underlying asynchronous feature services are executed synchronously via
    ``asyncio.run()``; calling this function from inside an active asyncio event
    loop is not supported and will raise a RuntimeError.
    """
    normalized_users = list(dict.fromkeys(user.strip() for user in user_ids if user.strip()))
    if not normalized_users:
        raise ValueError("At least one user ID is required")
    rules_for_user = rules_provider or (
        lambda user_id: alert_repository.list_rules(user_id, seed_if_empty=False)
    )
    service = AlertService(
        sources=sources or _default_sources(),
        event_writer=event_writer or DatabaseAlertEventWriter(),
    )
    total = {
        "users_seen": len(normalized_users),
        "rules_seen": 0,
        "signals_matched": 0,
        "events_created": 0,
        "rules_failed": 0,
        "users_failed": 0,
    }
    for user_id in normalized_users:
        try:
            result = service.evaluate_rules(user_id, rules_for_user(user_id))
            for key in ("rules_seen", "signals_matched", "events_created", "rules_failed"):
                total[key] += result[key]
        except Exception:
            total["users_failed"] += 1
            logger.exception("Alert evaluation failed for one user")
    return total


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    user_ids = os.getenv("ALERT_EVALUATOR_USER_IDS", "").split(",")
    result = run_alert_evaluation(user_ids=user_ids)
    print(json.dumps(result, sort_keys=True))
    if result["users_failed"] or result["rules_failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
