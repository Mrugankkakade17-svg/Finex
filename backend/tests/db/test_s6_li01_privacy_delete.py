"""PostgreSQL regression tests for privacy erasure ordering."""

import uuid

import pytest
from sqlalchemy import text

from app.config.settings import Settings
from app.services.privacy_registry import PrivacyRegistry

pytestmark = pytest.mark.postgres


@pytest.mark.asyncio
async def test_privacy_delete_removes_paper_children_before_account(postgres_db):
    user_id = str(uuid.uuid4())
    other_user_id = str(uuid.uuid4())
    account_id = str(uuid.uuid4())
    other_account_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    database_url = postgres_db.url.set(drivername="postgresql+psycopg").render_as_string(
        hide_password=False
    )

    async with postgres_db.begin() as connection:
        await connection.execute(
            text(
                """
                INSERT INTO finex.users (user_id, email, password_hash, name)
                VALUES (:user_id, :email, 'test-hash', 'S6-LI01 privacy test')
                """
            ),
            {"user_id": user_id, "email": f"{user_id}@privacy.test"},
        )
        await connection.execute(
            text(
                """
                INSERT INTO finex.users (user_id, email, password_hash, name)
                VALUES (:user_id, :email, 'test-hash', 'S6-LI01 other user')
                """
            ),
            {
                "user_id": other_user_id,
                "email": f"{other_user_id}@privacy.test",
            },
        )
        await connection.execute(
            text(
                """
                INSERT INTO finex.paper_accounts (account_id, user_id)
                VALUES (:account_id, :user_id)
                """
            ),
            {"account_id": account_id, "user_id": user_id},
        )
        await connection.execute(
            text(
                """
                INSERT INTO finex.paper_accounts (account_id, user_id)
                VALUES (:account_id, :user_id)
                """
            ),
            {"account_id": other_account_id, "user_id": other_user_id},
        )
        await connection.execute(
            text(
                """
                INSERT INTO finex.paper_ledger
                    (ledger_id, account_id, user_id, cash_delta_cents)
                VALUES (:ledger_id, :account_id, :user_id, 50000)
                """
            ),
            {
                "ledger_id": str(uuid.uuid4()),
                "account_id": account_id,
                "user_id": user_id,
            },
        )
        await connection.execute(
            text(
                """
                INSERT INTO finex.paper_orders (
                    order_id, account_id, user_id, idempotency_key,
                    request_fingerprint, instrument_id, exchange, side,
                    quantity, executed_price, notional_cents, fee_cents,
                    cash_delta_cents, quote_freshness
                ) VALUES (
                    :order_id, :account_id, :user_id, :idempotency_key,
                    :fingerprint, 'AAPL', 'NASDAQ', 'BUY', 1, 100, 10000,
                    10, -10010, 'DELAYED'
                )
                """
            ),
            {
                "order_id": order_id,
                "account_id": account_id,
                "user_id": user_id,
                "idempotency_key": f"privacy-{order_id}",
                "fingerprint": "a" * 64,
            },
        )
        await connection.execute(
            text(
                """
                INSERT INTO finex.paper_positions (
                    account_id, user_id, instrument_id, exchange,
                    quantity, average_cost, last_price
                ) VALUES (:account_id, :user_id, 'AAPL', 'NASDAQ', 1, 100, 100)
                """
            ),
            {"account_id": account_id, "user_id": user_id},
        )

    registry = PrivacyRegistry()
    registry.settings = Settings(
        app_persistence="postgresql",
        app_database_url=database_url,
    )
    deleted = registry.delete_user_data(user_id)
    assert deleted >= 5

    async with postgres_db.connect() as connection:
        for table in (
            "paper_positions",
            "paper_orders",
            "paper_ledger",
            "paper_accounts",
            "users",
        ):
            result = await connection.execute(
                text(f"SELECT count(*) FROM finex.{table} WHERE user_id = :user_id"),
                {"user_id": user_id},
            )
            assert result.scalar_one() == 0, f"{table} retained rows for deleted user"

        other_user_rows = await connection.execute(
            text(
                """
                SELECT
                    (SELECT count(*) FROM finex.users WHERE user_id = :user_id)
                    + (SELECT count(*) FROM finex.paper_accounts WHERE user_id = :user_id)
                """
            ),
            {"user_id": other_user_id},
        )
        assert other_user_rows.scalar_one() == 2
        await connection.execute(
            text("DELETE FROM finex.paper_accounts WHERE user_id = :user_id"),
            {"user_id": other_user_id},
        )
        await connection.execute(
            text("DELETE FROM finex.users WHERE user_id = :user_id"),
            {"user_id": other_user_id},
        )
