from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt_handler import create_access_token
from app.config.settings import get_settings
from app.main import app
from app.services.privacy_registry import (
    USER_TABLES,
    PrivacyRegistry,
    discover_migration_user_tables,
    privacy_registry,
)


def test_every_migration_user_table_is_registered():
    migrations = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    discovered = discover_migration_user_tables(migrations)
    registered = {table.name for table in USER_TABLES}
    assert discovered <= registered, "Unregistered migration user tables: " + ", ".join(
        sorted(discovered - registered)
    )


def test_sqlite_export_and_delete_are_user_isolated(tmp_path, monkeypatch):
    db_path = tmp_path / "privacy.sqlite3"
    monkeypatch.setenv("APP_PERSISTENCE", "sqlite")
    monkeypatch.setenv("LOCAL_DB_PATH", str(db_path))
    get_settings.cache_clear()

    registry = PrivacyRegistry()
    import sqlite3

    with sqlite3.connect(str(db_path)) as connection:
        connection.execute(
            "CREATE TABLE goals (user_id TEXT NOT NULL, goal_id TEXT NOT NULL, title TEXT)"
        )
        connection.executemany(
            "INSERT INTO goals (user_id, goal_id, title) VALUES (?, ?, ?)",
            [
                ("user-a", "goal-a", "A"),
                ("user-b", "goal-b", "B"),
            ],
        )
        connection.commit()

    exported = registry.export_user_data("user-a")
    assert exported["goals"] == [{"user_id": "user-a", "goal_id": "goal-a", "title": "A"}]

    deleted = registry.delete_user_data("user-a")
    assert deleted == 1

    with sqlite3.connect(str(db_path)) as connection:
        assert (
            connection.execute("SELECT COUNT(*) FROM goals WHERE user_id='user-a'").fetchone()[0]
            == 0
        )
        assert (
            connection.execute("SELECT COUNT(*) FROM goals WHERE user_id='user-b'").fetchone()[0]
            == 1
        )

    get_settings.cache_clear()


def test_registry_rejects_unregistered_migration_tables(tmp_path):
    migration = tmp_path / "fx_test.py"
    migration.write_text(
        'op.create_table("unexpected_user_data",\n'
        '    sa.Column("user_id", sa.Text(), nullable=False),\n'
        ")",
        encoding="utf-8",
    )
    registry = PrivacyRegistry()
    with pytest.raises(RuntimeError, match="unexpected_user_data"):
        registry.verify_registry_against_migrations(tmp_path)


def test_privacy_export_delete_endpoint_is_user_isolated(tmp_path, monkeypatch):
    db_path = tmp_path / "endpoint_privacy.sqlite3"
    monkeypatch.setenv("APP_PERSISTENCE", "sqlite")
    monkeypatch.setenv("LOCAL_DB_PATH", str(db_path))
    get_settings.cache_clear()
    privacy_registry.settings = get_settings()

    import sqlite3

    with sqlite3.connect(str(db_path)) as connection:
        connection.execute(
            "CREATE TABLE goals (user_id TEXT NOT NULL, goal_id TEXT NOT NULL, title TEXT)"
        )
        connection.executemany(
            "INSERT INTO goals (user_id, goal_id, title) VALUES (?, ?, ?)",
            [
                ("endpoint-a", "goal-a", "A"),
                ("endpoint-b", "goal-b", "B"),
            ],
        )

    client = TestClient(app)
    token = create_access_token(
        data={
            "sub": "endpoint-a@finex.test",
            "user_id": "endpoint-a",
            "roles": ["user"],
        }
    )
    headers = {"Authorization": f"Bearer {token}"}

    export_response = client.post(
        "/api/v1/privacy/action",
        json={"action": "EXPORT", "confirm_explicit": True},
        headers=headers,
    )
    assert export_response.status_code == 200
    download_url = export_response.json()["data"]["download_url"]
    bundle = client.get(download_url, headers=headers)
    assert bundle.status_code == 200
    assert bundle.json()["data"]["goals"][0]["user_id"] == "endpoint-a"
    assert all(row["user_id"] != "endpoint-b" for row in bundle.json()["data"]["goals"])

    delete_response = client.post(
        "/api/v1/privacy/action",
        json={"action": "DELETE", "confirm_explicit": True},
        headers=headers,
    )
    assert delete_response.status_code == 200

    with sqlite3.connect(str(db_path)) as connection:
        assert (
            connection.execute("SELECT COUNT(*) FROM goals WHERE user_id='endpoint-a'").fetchone()[
                0
            ]
            == 0
        )
        assert (
            connection.execute("SELECT COUNT(*) FROM goals WHERE user_id='endpoint-b'").fetchone()[
                0
            ]
            == 1
        )

    get_settings.cache_clear()
