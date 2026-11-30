"""Contract checks for the reversible S7-MR01 alert-events migration."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
from alembic.config import Config

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2]
VERSIONS = BACKEND_DIR / "alembic" / "versions"
MIGRATION_FILE = "fx_013_s7_mr01_alert_events.py"


def load_migration(monkeypatch: pytest.MonkeyPatch) -> tuple[ModuleType, Mock]:
    spec = importlib.util.spec_from_file_location(MIGRATION_FILE[:-3], VERSIONS / MIGRATION_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    recorder = Mock()
    monkeypatch.setattr(module, "op", recorder)
    return module, recorder


def _constraints(args: tuple[object, ...]) -> dict[str, object]:
    return {item.name: item for item in args if hasattr(item, "name") and not hasattr(item, "type")}


def test_migration_revision_follows_the_merged_sprint_six_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, _ = load_migration(monkeypatch)

    assert migration.revision == "s7mr01_fx013"
    assert migration.down_revision == "s6mr01_s5mr02_merge"


def test_upgrade_creates_user_scoped_events_with_dedupe_and_source_contracts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration(monkeypatch)
    migration.upgrade()

    call = recorder.create_table.call_args
    assert call.args[0] == "alert_events"
    assert call.kwargs["schema"] == "finex"
    columns = {item.name: item for item in call.args[1:] if hasattr(item, "type")}
    assert {
        "user_id",
        "event_id",
        "rule_id",
        "dedupe_key",
        "event_type",
        "payload",
        "created_at",
    } <= columns.keys()
    assert columns["dedupe_key"].nullable is False
    assert columns["payload"].nullable is False

    constraints = _constraints(call.args[1:])
    assert {
        "pk_alert_events",
        "uq_alert_events_user_dedupe_key",
        "fk_alert_events_user_id_users",
        "fk_alert_events_rule_owner",
        "ck_alert_events_event_type",
        "ck_alert_events_dedupe_key",
    } <= constraints.keys()
    assert constraints["uq_alert_events_user_dedupe_key"]._pending_colargs == [
        "user_id",
        "dedupe_key",
    ]
    owner_fk = constraints["fk_alert_events_rule_owner"]
    assert owner_fk.column_keys == ["user_id", "rule_id"]
    assert owner_fk.elements[0].target_fullname == "finex.alert_rules.user_id"
    assert owner_fk.elements[1].target_fullname == "finex.alert_rules.rule_id"

    assert [call.args[0] for call in recorder.create_index.call_args_list] == [
        "ix_alert_events_user_created_at",
        "ix_alert_events_user_rule_created_at",
    ]


def test_downgrade_drops_indexes_before_table(monkeypatch: pytest.MonkeyPatch) -> None:
    migration, recorder = load_migration(monkeypatch)
    migration.downgrade()

    assert [call.args[0] for call in recorder.drop_index.call_args_list] == [
        "ix_alert_events_user_rule_created_at",
        "ix_alert_events_user_created_at",
    ]
    assert recorder.drop_table.call_args.args == ("alert_events",)
    assert recorder.drop_table.call_args.kwargs == {"schema": "finex"}


def test_alembic_offline_upgrade_and_downgrade_generate_reversible_sql(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    command.upgrade(config, "s6mr01_s5mr02_merge:s7mr01_fx013", sql=True)
    upgrade_sql = capsys.readouterr().out
    assert "CREATE TABLE finex.alert_events" in upgrade_sql
    assert "uq_alert_events_user_dedupe_key" in upgrade_sql
    assert "fk_alert_events_rule_owner" in upgrade_sql
    assert "ck_alert_events_event_type" in upgrade_sql

    command.downgrade(config, "s7mr01_fx013:s6mr01_s5mr02_merge", sql=True)
    downgrade_sql = capsys.readouterr().out
    assert "DROP TABLE finex.alert_events" in downgrade_sql
    assert downgrade_sql.index("ix_alert_events_user_rule_created_at") < downgrade_sql.index(
        "DROP TABLE finex.alert_events"
    )

