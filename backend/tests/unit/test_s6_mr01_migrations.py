"""Unit and contract tests for the S6-MR01 reversible migration."""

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
MIGRATION_FILE = "fx_012_s6_mr01_news_sentiment_fraud.py"


def load_migration(monkeypatch: pytest.MonkeyPatch) -> tuple[ModuleType, Mock]:
    spec = importlib.util.spec_from_file_location(MIGRATION_FILE[:-3], VERSIONS / MIGRATION_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    recorder = Mock()
    monkeypatch.setattr(module, "op", recorder)
    return module, recorder


def _columns(args: tuple[object, ...]) -> set[str]:
    return {item.name for item in args if hasattr(item, "type")}


def _constraints(args: tuple[object, ...]) -> dict[str, object]:
    return {
        item.name: item
        for item in args
        if hasattr(item, "name") and not hasattr(item, "type")
    }


def test_migration_revision_and_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    migration, _ = load_migration(monkeypatch)
    assert migration.revision == "s6mr01_fx012"
    assert migration.down_revision == "s4li02_retirement_plans"


def test_upgrade_creates_all_tables_with_isolation_and_dedupe_contracts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration(monkeypatch)
    migration.upgrade()

    created_tables = {call.args[0]: call for call in recorder.create_table.call_args_list}
    assert list(created_tables) == [
        "news_articles",
        "sentiment_scores",
        "fraud_checks",
        "fraud_feedback",
    ]
    for call in created_tables.values():
        assert call.kwargs["schema"] == "finex"

    # news_articles: url_hash uniqueness and source/published_at columns
    news_args = created_tables["news_articles"].args[1:]
    assert {
        "article_id",
        "url",
        "url_hash",
        "title",
        "source",
        "ticker",
        "published_at",
        "created_at",
    } <= _columns(news_args)
    assert "uq_news_articles_url_hash" in _constraints(news_args)

    # sentiment_scores: model_version, informational flag, and article FK
    sent_args = created_tables["sentiment_scores"].args[1:]
    assert {
        "score_id",
        "article_id",
        "ticker",
        "label",
        "confidence",
        "model_version",
        "is_informational",
    } <= _columns(sent_args)
    assert {
        "fk_sentiment_scores_article_id",
        "uq_sentiment_scores_article_model",
        "ck_sentiment_scores_label",
        "ck_sentiment_scores_confidence",
    } <= set(_constraints(sent_args))

    # fraud_checks: user_id scoped PK + redacted_text storage
    fraud_args = created_tables["fraud_checks"].args[1:]
    fraud_cols = _columns(fraud_args)
    assert {
        "user_id",
        "check_id",
        "redacted_text",
        "risk_score",
        "risk_level",
        "model_version",
    } <= fraud_cols
    assert "raw_text" not in fraud_cols
    assert {
        "pk_fraud_checks",
        "fk_fraud_checks_user_id_users",
        "ck_fraud_checks_risk_level",
        "ck_fraud_checks_risk_score",
    } <= set(_constraints(fraud_args))

    # fraud_feedback: composite FK (user_id, check_id) prevents cross-user attachment
    fb_args = created_tables["fraud_feedback"].args[1:]
    fb_constraints = _constraints(fb_args)
    assert "fk_fraud_feedback_check_owner" in fb_constraints
    fk_owner = fb_constraints["fk_fraud_feedback_check_owner"]
    assert fk_owner.column_keys == ["user_id", "check_id"]


def test_downgrade_drops_indexes_and_tables_in_reverse_dependency_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration(monkeypatch)
    migration.downgrade()

    dropped_indexes = [call.args[0] for call in recorder.drop_index.call_args_list]
    assert dropped_indexes == [
        "ix_fraud_feedback_user_check_id",
        "ix_fraud_checks_user_created_at",
        "ix_sentiment_scores_article_id",
        "ix_sentiment_scores_ticker_scored_at",
        "ix_news_articles_ticker_published_at",
        "ix_news_articles_published_at",
    ]

    dropped_tables = [call.args[0] for call in recorder.drop_table.call_args_list]
    assert dropped_tables == [
        "fraud_feedback",
        "fraud_checks",
        "sentiment_scores",
        "news_articles",
    ]
    for call in recorder.drop_table.call_args_list:
        assert call.kwargs["schema"] == "finex"


def test_alembic_offline_sql_upgrade_and_downgrade_roundtrip(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    command.upgrade(config, "s4li02_retirement_plans:s6mr01_fx012", sql=True)
    upgrade_sql = capsys.readouterr().out
    assert "CREATE TABLE finex.news_articles" in upgrade_sql
    assert "CREATE TABLE finex.sentiment_scores" in upgrade_sql
    assert "CREATE TABLE finex.fraud_checks" in upgrade_sql
    assert "CREATE TABLE finex.fraud_feedback" in upgrade_sql
    assert "uq_news_articles_url_hash" in upgrade_sql

    command.downgrade(config, "s6mr01_fx012:s4li02_retirement_plans", sql=True)
    downgrade_sql = capsys.readouterr().out
    assert "DROP TABLE finex.fraud_feedback" in downgrade_sql
    assert "DROP TABLE finex.fraud_checks" in downgrade_sql
    assert "DROP TABLE finex.sentiment_scores" in downgrade_sql
    assert "DROP TABLE finex.news_articles" in downgrade_sql
