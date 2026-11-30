"""PostgreSQL contract tests for S7-MR01 alert-event ownership and deduplication."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.postgres


@pytest.mark.asyncio
async def test_alert_events_enforce_owner_rule_and_per_user_deduplication(postgres_db):
    async with postgres_db.connect() as connection:
        transaction = await connection.begin()
        try:
            user_a, user_b = str(uuid.uuid4()), str(uuid.uuid4())
            for user_id in (user_a, user_b):
                await connection.execute(
                    text(
                        """
                        INSERT INTO finex.users
                            (user_id, email, password_hash, name)
                        VALUES (:user_id, :email, 'test-hash', 'S7-MR01 test')
                        """
                    ),
                    {"user_id": user_id, "email": f"{user_id}@example.test"},
                )
                await connection.execute(
                    text(
                        """
                        INSERT INTO finex.alert_rules
                            (user_id, rule_id, rule_name, condition_type,
                             target_symbol_or_goal, comparison_operator, threshold_value,
                             cooldown_minutes, created_at)
                        VALUES (:user_id, :rule_id, 'Test rule', 'PRICE_THRESHOLD',
                                'TEST', 'GT', 100, 60, now())
                        """
                    ),
                    {"user_id": user_id, "rule_id": f"rule-{user_id}"},
                )

            event_values = {
                "user_id": user_a,
                "event_id": "event-a1",
                "rule_id": f"rule-{user_a}",
                "dedupe_key": "price:TEST:above:100",
                "event_type": "price",
            }
            insert_event = text(
                """
                INSERT INTO finex.alert_events
                    (user_id, event_id, rule_id, dedupe_key, event_type)
                VALUES (:user_id, :event_id, :rule_id, :dedupe_key, :event_type)
                """
            )
            await connection.execute(insert_event, event_values)

            # The same user's duplicate event is rejected by the database.
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(
                        insert_event,
                        {**event_values, "event_id": "event-a2"},
                    )

            # Dedupe keys are tenant scoped, so a different user may use the same key.
            await connection.execute(
                insert_event,
                {
                    **event_values,
                    "user_id": user_b,
                    "event_id": "event-b1",
                    "rule_id": f"rule-{user_b}",
                },
            )

            # A user cannot attach an event to another user's alert rule.
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(
                        insert_event,
                        {
                            **event_values,
                            "event_id": "event-cross-owner",
                            "rule_id": f"rule-{user_b}",
                            "dedupe_key": "cross-owner-key",
                        },
                    )

            # Unsupported sources and blank idempotency keys fail at the schema boundary.
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(
                        insert_event,
                        {
                            **event_values,
                            "event_id": "event-invalid-type",
                            "dedupe_key": "invalid-type-key",
                            "event_type": "unknown",
                        },
                    )
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(
                        insert_event,
                        {
                            **event_values,
                            "event_id": "event-empty-key",
                            "dedupe_key": "   ",
                        },
                    )

            counts = await connection.execute(
                text("SELECT user_id, count(*) FROM finex.alert_events GROUP BY user_id")
            )
            assert dict(counts.all()) == {user_a: 1, user_b: 1}
        finally:
            await transaction.rollback()

