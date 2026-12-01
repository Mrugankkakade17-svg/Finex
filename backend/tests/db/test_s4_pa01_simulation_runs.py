"""PostgreSQL persistence and owner-isolation test for saved simulations."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import text

from app.config.settings import Settings
from app.repositories.simulation_repository import SimulationRepository

pytestmark = pytest.mark.postgres


@pytest.mark.asyncio
async def test_simulation_run_storage_is_owner_scoped_and_cascades(postgres_db) -> None:
    database_url = os.getenv("DATABASE_URL")
    assert database_url
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())
    settings = Settings(app_persistence="postgresql", app_database_url=database_url)
    repository = SimulationRepository(settings=settings)
    run_id = str(uuid.uuid4())

    async with postgres_db.begin() as connection:
        for user_id in (user_a, user_b):
            await connection.execute(
                text(
                    """
                    INSERT INTO finex.users (user_id, email, password_hash, name)
                    VALUES (:user_id, :email, 'test-hash', 'simulation isolation test')
                    """
                ),
                {"user_id": user_id, "email": f"{user_id}@example.test"},
            )

    try:
        repository.create(
            user_id=user_a,
            run_id=run_id,
            created_at="2026-11-28T00:00:00+00:00",
            config={"seed": 5},
            result={"actual_seed": 5, "final_values": [10.0]},
        )

        assert repository.get_for_user(user_a, run_id) is not None
        assert repository.get_for_user(user_b, run_id) is None
        assert [row["run_id"] for row in repository.list_for_user(user_a)] == [run_id]
        assert repository.list_for_user(user_b) == []
    finally:
        async with postgres_db.begin() as connection:
            await connection.execute(
                text("DELETE FROM finex.users WHERE user_id = :user_id"), {"user_id": user_a}
            )
            await connection.execute(
                text("DELETE FROM finex.users WHERE user_id = :user_id"), {"user_id": user_b}
            )

    assert repository.get_for_user(user_a, run_id) is None
