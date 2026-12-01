"""PostgreSQL persistence for fraud analyses and owner-scoped feedback."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from app.config.settings import get_settings
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.schemas.scam import ScamAnalysisResponse


class FraudRepositoryError(RuntimeError):
    """Safe, caller-facing failure for fraud persistence operations."""


class FraudRepository:
    """Persist redacted scam analysis and false-positive feedback in S6-MR01 tables."""

    def _connect(self):
        settings = get_settings()
        if settings.app_persistence != "postgresql" or not settings.app_database_url.strip():
            raise FraudRepositoryError("Fraud persistence requires PostgreSQL configuration.")
        try:
            return psycopg.connect(postgres_dsn(settings.app_database_url), row_factory=dict_row)
        except (psycopg.Error, OSError, ValueError) as exc:
            raise FraudRepositoryError("Fraud persistence is unavailable.") from exc

    def save_check(self, user_id: str, analysis: ScamAnalysisResponse) -> None:
        """Store only the already-redacted analysis text and its derived result."""
        matched_rules = [
            {
                "rule_id": item.rule_id,
                "matched_patterns": item.matched_patterns,
            }
            for item in analysis.rule_evaluation.triggered_rules
        ]
        statement = """
            INSERT INTO finex.fraud_checks (
                user_id, check_id, redacted_text, risk_score, risk_level,
                matched_rules_json, classifier_label, model_version
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, check_id) DO NOTHING
        """
        try:
            with self._connect() as connection:
                connection.execute(
                    statement,
                    (
                        user_id,
                        analysis.analysis_id,
                        analysis.redaction.redacted_text,
                        analysis.risk_score,
                        analysis.risk_level.lower(),
                        json.dumps(matched_rules, ensure_ascii=False),
                        "SCAM" if analysis.classifier_result.is_scam else "BENIGN",
                        analysis.classifier_result.model_version,
                    ),
                )
        except FraudRepositoryError:
            raise
        except (psycopg.Error, OSError, ValueError, TypeError) as exc:
            raise FraudRepositoryError("Fraud analysis could not be saved.") from exc

    def submit_feedback(
        self,
        *,
        user_id: str,
        check_id: str,
        feedback_id: str,
        feedback_label: str,
        notes: str | None,
    ) -> dict[str, Any] | None:
        """Insert feedback only when the referenced check belongs to this user."""
        statement = """
            INSERT INTO finex.fraud_feedback (
                user_id, feedback_id, check_id, is_false_positive, feedback_label, notes
            )
            SELECT %s, %s, %s, TRUE, %s, %s
            WHERE EXISTS (
                SELECT 1 FROM finex.fraud_checks
                WHERE user_id = %s AND check_id = %s
            )
            RETURNING user_id, feedback_id, check_id, is_false_positive,
                      feedback_label, notes, created_at
        """
        try:
            with self._connect() as connection:
                row = connection.execute(
                    statement,
                    (
                        user_id,
                        feedback_id,
                        check_id,
                        feedback_label,
                        notes,
                        user_id,
                        check_id,
                    ),
                ).fetchone()
            return self._serialize_feedback(row) if row else None
        except FraudRepositoryError:
            raise
        except (psycopg.Error, OSError, ValueError, TypeError) as exc:
            raise FraudRepositoryError("Feedback could not be saved.") from exc

    def get_feedback(self, *, user_id: str, feedback_id: str) -> dict[str, Any] | None:
        statement = """
            SELECT user_id, feedback_id, check_id, is_false_positive,
                   feedback_label, notes, created_at
            FROM finex.fraud_feedback
            WHERE user_id = %s AND feedback_id = %s
        """
        try:
            with self._connect() as connection:
                row = connection.execute(statement, (user_id, feedback_id)).fetchone()
            return self._serialize_feedback(row) if row else None
        except FraudRepositoryError:
            raise
        except (psycopg.Error, OSError, ValueError, TypeError) as exc:
            raise FraudRepositoryError("Feedback could not be retrieved.") from exc

    def list_feedback(self, *, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        statement = """
            SELECT user_id, feedback_id, check_id, is_false_positive,
                   feedback_label, notes, created_at
            FROM finex.fraud_feedback
            WHERE user_id = %s
            ORDER BY created_at DESC, feedback_id ASC
            LIMIT %s
        """
        try:
            with self._connect() as connection:
                rows = connection.execute(statement, (user_id, limit)).fetchall()
            return [self._serialize_feedback(row) for row in rows]
        except FraudRepositoryError:
            raise
        except (psycopg.Error, OSError, ValueError, TypeError) as exc:
            raise FraudRepositoryError("Feedback could not be retrieved.") from exc

    @staticmethod
    def _serialize_feedback(row: Any) -> dict[str, Any]:
        if row is None:
            raise ValueError("Cannot serialize an empty feedback row.")
        created_at = row["created_at"]
        if isinstance(created_at, datetime):
            created_at = created_at.isoformat()
        return {
            "feedback_id": str(row["feedback_id"]),
            "analysis_id": str(row["check_id"]),
            "user_id": str(row["user_id"]),
            "feedback_category": str(row["feedback_label"]),
            "user_comments": row["notes"],
            "created_at": str(created_at),
            "status": "SUBMITTED",
        }


fraud_repository = FraudRepository()
