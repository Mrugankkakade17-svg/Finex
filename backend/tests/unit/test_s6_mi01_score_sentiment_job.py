"""Unit tests for S6-MI01 asynchronous news sentiment scoring job."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import pytest

from app.adapters.sentiment import (
    DEFAULT_LEXICON_VERSION,
    FinBERTSentimentAdapter,
    LexiconSentimentAdapter,
    ResilientSentimentAdapter,
)
from app.config.settings import Settings
from app.jobs.score_sentiment import (
    FETCH_PENDING_SQL,
    INSERT_SENTIMENT_SQL,
    PendingArticle,
    PostgresSentimentStore,
    SentimentJobError,
    SentimentScoreRecord,
    build_score_record,
    deterministic_score_id,
    main,
    run_sentiment_scoring_job,
)
from app.ports.sentiment_port import SentimentInput


def _pg_settings() -> Settings:
    return Settings(app_persistence="postgresql", app_database_url="postgresql://example/db")


def _article(
    article_id: str = "art-1",
    title: str = "Company reports strong profit growth",
    summary: str | None = "Margins expanded steadily.",
    ticker: str | None = "INFY",
) -> PendingArticle:
    return PendingArticle(
        article_id=article_id,
        title=title,
        summary=summary,
        source="Wire",
        ticker=ticker,
        published_at=datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc),
    )


class InMemorySentimentStore:
    """Fake SentimentStore enforcing unique (article_id, model_version) idempotency."""

    def __init__(
        self,
        articles: list[Any] | None = None,
        *,
        fail_fetch: bool = False,
        fail_article_ids: set[str] | None = None,
        skip_finbert_for_lexicon: bool = True,
    ) -> None:
        self.articles = list(articles or [])
        self.fail_fetch = fail_fetch
        self.fail_article_ids = fail_article_ids or set()
        self.skip_finbert_for_lexicon = skip_finbert_for_lexicon
        self.records: dict[tuple[str, str], SentimentScoreRecord] = {}
        self.closed = False

    def fetch_pending_articles(self, model_version: str, limit: int) -> list[Any]:
        if self.fail_fetch:
            raise RuntimeError("DB read timeout")
        pending: list[Any] = []
        for article in self.articles:
            aid = getattr(article, "article_id", None)
            if isinstance(aid, str) and (aid, model_version) in self.records:
                continue
            if (
                self.skip_finbert_for_lexicon
                and model_version.startswith("lexicon:")
                and isinstance(aid, str)
                and any(
                    k_aid == aid and k_ver.startswith("finbert:") for (k_aid, k_ver) in self.records
                )
            ):
                continue
            pending.append(article)
            if len(pending) >= limit:
                break
        return pending

    def save_score(self, record: SentimentScoreRecord) -> bool:
        if record.article_id in self.fail_article_ids:
            raise RuntimeError("DB write constraint error")
        key = (record.article_id, record.model_version)
        if key in self.records:
            return False
        self.records[key] = record
        return True

    def close(self) -> None:
        self.closed = True


class TestScoreSentimentJob:
    def test_no_pending_articles(self) -> None:
        store = InMemorySentimentStore(articles=[])
        res = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(),
            store=store,
        )
        assert res.articles_fetched == 0
        assert res.articles_scored == 0
        assert res.articles_persisted == 0
        assert res.articles_failed == 0
        assert res.errors == ()

    def test_one_and_multiple_valid_articles_persisted_with_informational_flag(self) -> None:
        store = InMemorySentimentStore(
            articles=[
                _article("art-1", "Strong earnings growth beats estimates", ticker="tcs"),
                _article("art-2", "Bank warns of severe losses and default risk", ticker="sbin"),
            ]
        )
        res = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(),
            store=store,
        )
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert res.articles_fetched == 2
        assert res.articles_scored == 2
        assert res.articles_persisted == 2
        assert res.articles_failed == 0

        rec1 = store.records[("art-1", DEFAULT_LEXICON_VERSION)]
        rec2 = store.records[("art-2", DEFAULT_LEXICON_VERSION)]
        assert rec1.label == "positive"
        assert rec1.ticker == "TCS"
        assert rec1.confidence == 0.0
        assert rec1.is_informational is True
        assert rec2.label == "negative"
        assert rec2.ticker == "SBIN"
        assert rec2.is_informational is True

    def test_empty_and_malformed_articles_are_never_scored_as_neutral(self) -> None:
        store = InMemorySentimentStore(
            articles=[
                _article("art-empty", title="   ", summary=None),
                "not-a-pending-article",
                _article("art-good", title="Robust revenue expansion", summary=None),
            ]
        )
        res = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(),
            store=store,
        )
        assert res.articles_fetched == 3
        assert res.articles_skipped_empty == 1
        assert res.articles_failed == 1
        assert res.articles_scored == 1
        assert res.articles_persisted == 1
        assert ("art-empty", DEFAULT_LEXICON_VERSION) not in store.records
        assert ("art-good", DEFAULT_LEXICON_VERSION) in store.records

    def test_per_article_adapter_failure_isolated_and_does_not_corrupt_others(self) -> None:
        class FlakyAdapter(LexiconSentimentAdapter):
            def score(self, item: SentimentInput):
                if item.article_id == "art-bad":
                    raise RuntimeError("transient tokenizer failure")
                return super().score(item)

        store = InMemorySentimentStore(
            articles=[
                _article("art-bad", "Good profit"),
                _article("art-ok", "Strong profit momentum"),
            ]
        )
        res = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=FlakyAdapter(),
            store=store,
        )
        assert res.articles_failed == 1
        assert res.articles_persisted == 1
        assert "art-bad: RuntimeError" in res.errors
        assert ("art-bad", DEFAULT_LEXICON_VERSION) not in store.records
        assert ("art-ok", DEFAULT_LEXICON_VERSION) in store.records

    def test_database_write_failure_not_reported_as_persisted(self) -> None:
        store = InMemorySentimentStore(
            articles=[
                _article("art-fail-db", "Strong profit growth"),
                _article("art-ok-db", "Solid growth"),
            ],
            fail_article_ids={"art-fail-db"},
        )
        res = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(),
            store=store,
        )
        assert res.articles_scored == 2
        assert res.articles_persisted == 1
        assert res.articles_failed == 1
        assert "art-fail-db: persist:RuntimeError" in res.errors
        assert ("art-fail-db", DEFAULT_LEXICON_VERSION) not in store.records
        assert ("art-ok-db", DEFAULT_LEXICON_VERSION) in store.records

    def test_rerun_idempotency_and_model_version_upgrade(self) -> None:
        art = _article("art-1", "Strong profit surge")
        store = InMemorySentimentStore(articles=[art])

        first = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(),
            store=store,
        )
        second = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(),
            store=store,
        )
        assert first.articles_persisted == 1
        assert second.articles_fetched == 0
        assert second.articles_persisted == 0

        # Upgrading to FinBERT version scores new version without overwriting lexicon row
        class FakeBackend:
            def predict_proba(self, texts):
                return [{"positive": 0.95, "negative": 0.02, "neutral": 0.03} for _ in texts]

        finbert = FinBERTSentimentAdapter(revision="v2", backend=FakeBackend())
        third = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=finbert,
            store=store,
        )
        assert third.articles_fetched == 1
        assert third.articles_persisted == 1
        assert ("art-1", DEFAULT_LEXICON_VERSION) in store.records
        assert ("art-1", finbert.model_version) in store.records
        assert store.records[("art-1", finbert.model_version)].confidence == 0.95

        # Subsequent fallback lexicon run skips already FinBERT-scored article
        fourth = run_sentiment_scoring_job(
            settings=_pg_settings(),
            adapter=LexiconSentimentAdapter(lexicon_version="lexicon:v2"),
            store=store,
        )
        assert fourth.articles_fetched == 0

    def test_database_unavailable_and_store_resource_cleanup(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Wrong persistence backend
        with pytest.raises(SentimentJobError, match="APP_PERSISTENCE=postgresql"):
            run_sentiment_scoring_job(
                settings=Settings(app_persistence="sqlite", app_database_url=""),
                adapter=LexiconSentimentAdapter(),
            )

        # Missing URL (defensive check even if constructed bypassing validator)
        with pytest.raises(SentimentJobError, match="APP_DATABASE_URL"):
            run_sentiment_scoring_job(
                settings=Settings.model_construct(
                    app_persistence="postgresql", app_database_url=""
                ),
                adapter=LexiconSentimentAdapter(),
            )

        # Connection failure
        monkeypatch.setattr(
            "app.jobs.score_sentiment.psycopg.connect",
            lambda _dsn, **_kwargs: (_ for _ in ()).throw(OSError("connection refused")),
        )
        with pytest.raises(SentimentJobError, match="PostgreSQL connection unavailable"):
            run_sentiment_scoring_job(
                settings=_pg_settings(),
                adapter=LexiconSentimentAdapter(),
            )

        # Owned store is always closed even when fetch_pending fails
        owned = InMemorySentimentStore(fail_fetch=True)
        with pytest.raises(SentimentJobError, match="Failed to fetch pending articles"):
            run_sentiment_scoring_job(
                settings=_pg_settings(),
                adapter=LexiconSentimentAdapter(),
                store_factory=lambda _url: owned,
            )
        assert owned.closed is True

    def test_postgres_store_transaction_rollback_and_conflict_sql(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events: list[str] = []
        executed_sql: list[str] = []

        class FakeCursor:
            rowcount = 1

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def execute(self, sql, params):
                executed_sql.append(sql)
                if params[1] == "art-rollback":
                    raise RuntimeError("DB constraint violation")

        class FakeTransaction:
            def __enter__(self):
                events.append("begin")
                return self

            def __exit__(self, exc_type, *_args):
                events.append("rollback" if exc_type else "commit")
                return False

        class FakeConnection:
            def transaction(self):
                return FakeTransaction()

            def cursor(self):
                return FakeCursor()

            def close(self):
                events.append("close")

        connect_calls: list[dict[str, object]] = []

        def _fake_connect(dsn: str, **kwargs: object) -> FakeConnection:
            connect_calls.append({"dsn": dsn, **kwargs})
            return FakeConnection()

        monkeypatch.setattr("app.jobs.score_sentiment.psycopg.connect", _fake_connect)

        store = PostgresSentimentStore("postgresql://example/db")
        lex = LexiconSentimentAdapter()
        rec_ok = build_score_record(
            _article("art-ok"), lex.score(SentimentInput("art-ok", "Profit"))
        )
        rec_bad = build_score_record(
            _article("art-rollback"), lex.score(SentimentInput("art-rollback", "Loss"))
        )

        assert store.save_score(rec_ok) is True
        with pytest.raises(RuntimeError, match="DB constraint violation"):
            store.save_score(rec_bad)
        store.close()

        assert connect_calls == [{"dsn": "postgresql://example/db", "autocommit": True}]
        assert events == ["begin", "commit", "begin", "rollback", "close"]
        assert "ON CONFLICT (article_id, model_version) DO NOTHING" in INSERT_SENTIMENT_SQL
        assert "WHERE NOT EXISTS" in FETCH_PENDING_SQL
        assert len(executed_sql) == 2

    def test_logging_does_not_expose_full_article_body(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        secret_body = "UNIQUE_SENSITIVE_ARTICLE_BODY_TEXT_12345 strong profit growth"
        store = InMemorySentimentStore(articles=[_article("art-log", title=secret_body)])
        with caplog.at_level(logging.INFO):
            run_sentiment_scoring_job(
                settings=_pg_settings(),
                adapter=LexiconSentimentAdapter(),
                store=store,
            )
        assert "UNIQUE_SENSITIVE_ARTICLE_BODY_TEXT_12345" not in caplog.text

    def test_cli_exit_codes_dry_run_and_help(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        store = InMemorySentimentStore(articles=[_article("art-cli", "Strong profit growth")])
        monkeypatch.setattr(
            "app.jobs.score_sentiment.create_sentiment_adapter",
            lambda **_kwargs: LexiconSentimentAdapter(),
        )
        monkeypatch.setattr(
            "app.jobs.score_sentiment.get_settings",
            lambda: _pg_settings(),
        )
        monkeypatch.setattr(
            "app.jobs.score_sentiment.PostgresSentimentStore",
            lambda _url: store,
        )

        # Dry run exits 0 and writes no DB rows
        code_dry = main(["--provider", "lexicon", "--dry-run"])
        assert code_dry == 0
        payload_dry = json.loads(capsys.readouterr().out)
        assert payload_dry["dry_run"] is True
        assert payload_dry["articles_scored"] == 1
        assert payload_dry["articles_persisted"] == 0
        assert store.records == {}

        # Real run exits 0 and writes 1 row
        code_ok = main(["--provider", "lexicon", "--limit", "10"])
        assert code_ok == 0
        payload_ok = json.loads(capsys.readouterr().out)
        assert payload_ok["articles_persisted"] == 1

        # Partial/per-article failure exits 1
        fail_store = InMemorySentimentStore(
            articles=[_article("art-fail", "Strong profit")],
            fail_article_ids={"art-fail"},
        )
        monkeypatch.setattr(
            "app.jobs.score_sentiment.PostgresSentimentStore",
            lambda _url: fail_store,
        )
        assert main(["--provider", "lexicon"]) == 1

        # Unrecoverable config failure exits 1 cleanly
        monkeypatch.setattr(
            "app.jobs.score_sentiment.get_settings",
            lambda: Settings(app_persistence="sqlite", app_database_url=""),
        )
        assert main([]) == 1

        # --help exits cleanly with SystemExit(0)
        with pytest.raises(SystemExit) as help_exc:
            main(["--help"])
        assert help_exc.value.code == 0

    def test_resilient_fallback_determines_active_version_before_fetching(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "app.adapters.sentiment.finbert_adapter.FinBERTSentimentAdapter.ensure_ready",
            lambda _self: (_ for _ in ()).throw(
                __import__(
                    "app.ports.sentiment_port", fromlist=["SentimentModelLoadError"]
                ).SentimentModelLoadError("missing weights")
            ),
        )
        resilient = ResilientSentimentAdapter(
            finbert_adapter=FinBERTSentimentAdapter(),
            lexicon_adapter=LexiconSentimentAdapter(),
            allow_lexicon_fallback=True,
            execution_context="job",
        )
        store = InMemorySentimentStore(articles=[_article("art-1", "Strong earnings growth")])
        res = run_sentiment_scoring_job(settings=_pg_settings(), adapter=resilient, store=store)
        assert res.scoring_method == "lexicon"
        assert res.model_version == DEFAULT_LEXICON_VERSION
        assert store.records[("art-1", DEFAULT_LEXICON_VERSION)].model_version == (
            DEFAULT_LEXICON_VERSION
        )
        assert deterministic_score_id("art-1", DEFAULT_LEXICON_VERSION) == (
            store.records[("art-1", DEFAULT_LEXICON_VERSION)].score_id
        )
