"""Database-level fraud persistence tests for owner isolation."""

from __future__ import annotations

import os
from uuid import uuid4

import psycopg
import pytest

from app.ports.adapters.postgres_local_store import postgres_dsn


@pytest.mark.postgres
def test_fraud_feedback_composite_owner_constraint_and_redacted_storage():
    database_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL is required for fraud persistence integration tests.")
    dsn = postgres_dsn(database_url)
    suffix = uuid4().hex
    user_a = f"fraud-a-{suffix}"
    user_b = f"fraud-b-{suffix}"
    check_id = f"check-{suffix}"
    feedback_id = f"feedback-{suffix}"

    try:
        with psycopg.connect(dsn) as connection:
            connection.execute(
                """
                INSERT INTO finex.users (user_id, email, password_hash, name)
                VALUES (%s, %s, %s, %s), (%s, %s, %s, %s)
                """,
                (
                    user_a,
                    f"{user_a}@example.test",
                    "test-hash",
                    "Fraud Test A",
                    user_b,
                    f"{user_b}@example.test",
                    "test-hash",
                    "Fraud Test B",
                ),
            )
            connection.execute(
                """
                INSERT INTO finex.fraud_checks (
                    user_id, check_id, redacted_text, risk_score, risk_level,
                    model_version
                ) VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (user_b, check_id, "OTP [REDACTED_OTP_PIN]", 0.9, "high", "test-v1"),
            )

        with psycopg.connect(dsn) as connection:
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                with connection.transaction():
                    connection.execute(
                        """
                        INSERT INTO finex.fraud_feedback (
                            user_id, feedback_id, check_id,
                            is_false_positive, feedback_label
                        ) VALUES (%s, %s, %s, TRUE, %s)
                        """,
                        (user_a, feedback_id, check_id, "FALSE_ALARM"),
                    )
    finally:
        with psycopg.connect(dsn) as connection:
            connection.execute(
                "DELETE FROM finex.fraud_checks WHERE user_id = %s AND check_id = %s",
                (user_b, check_id),
            )
            connection.execute("DELETE FROM finex.users WHERE user_id = %s", (user_a,))
            connection.execute("DELETE FROM finex.users WHERE user_id = %s", (user_b,))
