"""Anomaly service integration with persisted, owner-scoped spending records."""

from pathlib import Path

from app.config.settings import Settings
from app.repositories.spending_repository import SpendingRepository
from app.services.anomaly_service import get_spending_anomalies


def test_detector_reads_only_the_requested_users_transactions(tmp_path: Path) -> None:
    repository = SpendingRepository(tmp_path / "anomalies.sqlite3")
    repository.settings = Settings(app_persistence="sqlite")
    repository.list_transactions("owner-a")
    repository.list_transactions("owner-b")

    with repository._sqlite_connection() as connection, connection:
        records = []
        for owner in ("owner-a", "owner-b"):
            for month, amount in zip(range(5, 11), ("100", "110", "100", "105", "95", "100")):
                records.append(
                    (
                        owner,
                        f"{owner}-{month}",
                        f"2026-{month:02d}-10",
                        "MASKED STORE",
                        amount,
                        "Groceries",
                    )
                )
        records.extend(
            [
                ("owner-a", "a-current", "2026-11-10", "MASKED STORE", "110", "Groceries"),
                ("owner-b", "b-current", "2026-11-10", "MASKED STORE", "10000", "Groceries"),
            ]
        )
        connection.executemany(
            """INSERT INTO spending_transactions (
                user_id, transaction_id, date, description_masked, amount, category
            ) VALUES (?, ?, ?, ?, ?, ?)""",
            records,
        )

    owner_a = get_spending_anomalies("owner-a", period_month="2026-11", repository=repository)
    owner_b = get_spending_anomalies("owner-b", period_month="2026-11", repository=repository)

    assert [(item.category, item.is_anomaly) for item in owner_a] == [("Groceries", False)]
    assert [(item.category, item.is_anomaly) for item in owner_b] == [("Groceries", True)]
