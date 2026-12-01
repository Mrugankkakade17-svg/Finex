"""PostgreSQL integration tests for S6-MI01 sentiment persistence and idempotency."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest

from app.adapters.sentiment import (
    DEFAULT_LEXICON_VERSION,
    FinBERTSentimentAdapter,
    LexiconSentimentAdapter,
)
from app.config.settings import Settings
from app.jobs.score_sentiment import PostgresSentimentStore, run_sentiment_scoring_job
from app.ports.adapters.postgres_local_store import postgres_dsn


class _FakeFinBERTBackend:
    def predict_proba(self, texts):
        return [{"positive": 0.91, "negative": 0.04, "neutral": 0.05} for _ in texts]


@pytest.mark.postgres
def test_sentiment_job_postgres_persistence_idempotency_and_fk_integrity() -> None:
    database_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL is required for S6-MI01 sentiment integration tests.")

    dsn = postgres_dsn(database_url)
    suffix = uuid4().hex[:12]
    article_id = f"s6mi01-art-{suffix}"
    url = f"https://news.example.test/s6-mi01/{suffix}"
    url_hash = f"hash-{suffix}".ljust(64, "0")
    published_at = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)

    settings = Settings(app_persistence="postgresql", app_database_url=database_url)

    try:
        with psycopg.connect(dsn) as conn:
            conn.execute(
                """
                INSERT INTO finex.news_articles (
                    article_id, url, url_hash, title, summary, source, ticker, published_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    article_id,
                    url,
                    url_hash,
                    "HDFC Bank reports strong profit growth and beats estimates",
                    "Margins expanded cleanly.",
                    "TestWire",
                    "HDFCBANK",
                    published_at,
                ),
            )

        # 1. Run lexicon scoring twice -> exactly 1 row created (idempotent rerun)
        first = run_sentiment_scoring_job(
            settings=settings,
            adapter=LexiconSentimentAdapter(),
            limit=500,
        )
        second = run_sentiment_scoring_job(
            settings=settings,
            adapter=LexiconSentimentAdapter(),
            limit=500,
        )
        assert first.articles_persisted >= 1
        assert second.articles_persisted == 0

        # 2. Verify stored database fields match S6-MR01 schema contract
        with psycopg.connect(dsn) as conn:
            rows = conn.execute(
                """
                SELECT article_id, ticker, label, confidence, model_version, is_informational
                FROM finex.sentiment_scores
                WHERE article_id = %s
                """,
                (article_id,),
            ).fetchall()
        assert rows == [(article_id, "HDFCBANK", "positive", 0.0, DEFAULT_LEXICON_VERSION, True)]

        # 3. Verify model version upgrade persists a separate versioned row cleanly
        finbert = FinBERTSentimentAdapter(revision="pg-test-v1", backend=_FakeFinBERTBackend())
        upgraded = run_sentiment_scoring_job(
            settings=settings,
            adapter=finbert,
            limit=500,
        )
        assert upgraded.articles_persisted >= 1

        with psycopg.connect(dsn) as conn:
            versions = conn.execute(
                """
                SELECT model_version, label, confidence
                FROM finex.sentiment_scores
                WHERE article_id = %s
                ORDER BY model_version ASC
                """,
                (article_id,),
            ).fetchall()
        assert versions == [
            (finbert.model_version, "positive", pytest.approx(0.91)),
            (DEFAULT_LEXICON_VERSION, "positive", 0.0),
        ]

        # 4. Verify FK constraint rejects orphan sentiment rows cleanly and rolls back
        store = PostgresSentimentStore(database_url)
        try:
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                with store._connection.transaction():
                    store._connection.execute(
                        """
                        INSERT INTO finex.sentiment_scores (
                            score_id, article_id, ticker, label, confidence,
                            model_version, is_informational, scored_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, TRUE, now())
                        """,
                        (
                            f"orphan-{suffix}",
                            f"missing-article-{suffix}",
                            "TEST",
                            "neutral",
                            0.0,
                            DEFAULT_LEXICON_VERSION,
                        ),
                    )
        finally:
            store.close()
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute("DELETE FROM finex.news_articles WHERE article_id = %s", (article_id,))
