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
    ResilientSentimentAdapter,
)
from app.config.settings import Settings
from app.jobs.score_sentiment import (
    PendingArticle,
    PostgresSentimentStore,
    build_score_record,
    fallback_model_version,
    run_sentiment_scoring_job,
)
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.sentiment_port import SentimentInput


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


@pytest.mark.postgres
def test_sentiment_job_postgres_per_article_fallback_non_starvation_and_upgrades() -> None:
    database_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL is required for S6-MI01 sentiment integration tests.")

    dsn = postgres_dsn(database_url)
    suffix = uuid4().hex[:10]
    art_fail = f"s6mi01-fb-fail-{suffix}"
    art_upgrade = f"s6mi01-fb-upg-{suffix}"
    art_old = f"s6mi01-fb-old-{suffix}"
    all_ids = (art_fail, art_upgrade, art_old)

    settings = Settings(app_persistence="postgresql", app_database_url=database_url)

    class _SelectiveBackend:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def predict_proba(self, texts):
            text = texts[0]
            self.seen.append(text)
            if f"PERSISTENT_FAIL_{suffix}" in text:
                raise RuntimeError("synthetic per-article FinBERT OOM")
            return [{"positive": 0.91, "negative": 0.04, "neutral": 0.05}]

    # Pre-clear any stale unscored rows? No, isolate by far-future timestamps or ordering:
    # Use timestamps far in the future so these 3 articles sort ahead of any pre-existing fixtures.
    t_old = datetime(2099, 1, 1, 10, 0, tzinfo=timezone.utc)
    t_mid = datetime(2099, 1, 1, 11, 0, tzinfo=timezone.utc)
    t_new = datetime(2099, 1, 1, 12, 0, tzinfo=timezone.utc)

    try:
        with psycopg.connect(dsn) as conn:
            for aid, ts, title in (
                (art_old, t_old, "Older bank reports strong profit growth"),
                (art_upgrade, t_mid, "Mid insurer reports solid earnings expansion"),
                (art_fail, t_new, f"PERSISTENT_FAIL_{suffix} firm warns of severe default risk"),
            ):
                conn.execute(
                    """
                    INSERT INTO finex.news_articles (
                        article_id, url, url_hash, title, summary, source, ticker, published_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        aid,
                        f"https://news.example.test/s6-mi01/{aid}",
                        f"hash-{aid}".ljust(64, "0")[:64],
                        title,
                        "Detailed summary.",
                        "TestWire",
                        "TEST",
                        ts,
                    ),
                )

        # Standalone lexicon scores the mid article first
        store = PostgresSentimentStore(database_url)
        try:
            lex_adapter = LexiconSentimentAdapter()
            mid_article = PendingArticle(
                article_id=art_upgrade,
                title="Mid insurer reports solid earnings expansion",
                summary="Detailed summary.",
                source="TestWire",
                ticker="TEST",
                published_at=t_mid,
            )
            lex_res = lex_adapter.score(
                SentimentInput(
                    article_id=mid_article.article_id,
                    title=mid_article.title,
                    summary=mid_article.summary,
                    source=mid_article.source,
                    ticker=mid_article.ticker,
                    published_at=mid_article.published_at,
                )
            )
            standalone_record = build_score_record(mid_article, lex_res)
            assert store.save_score(standalone_record) is True
            # Duplicate conflict stays idempotent and returns False
            assert store.save_score(standalone_record) is False
        finally:
            store.close()

        backend = _SelectiveBackend()
        finbert = FinBERTSentimentAdapter(revision=f"fb-{suffix}", backend=backend)
        resilient = ResilientSentimentAdapter(
            finbert_adapter=finbert,
            lexicon_adapter=LexiconSentimentAdapter(),
            allow_lexicon_fallback=True,
            execution_context="job",
        )
        fallback_ver = fallback_model_version(finbert.model_version)

        # Run 1 (limit=1): picks newest art_fail, fails FinBERT inference, persists fallback row
        first = run_sentiment_scoring_job(settings=settings, adapter=resilient, limit=1)
        assert first.articles_fetched == 1
        assert first.articles_persisted == 1
        assert first.articles_failed == 0

        # Run 2 (limit=2): art_fail must NOT starve art_upgrade or art_old
        backend.seen.clear()
        second = run_sentiment_scoring_job(settings=settings, adapter=resilient, limit=2)
        assert second.articles_fetched == 2
        assert second.articles_persisted == 2
        assert all(f"PERSISTENT_FAIL_{suffix}" not in text for text in backend.seen)

        # Run 3: idempotent — neither fallback row nor FinBERT rows re-selected
        backend.seen.clear()
        run_sentiment_scoring_job(settings=settings, adapter=resilient, limit=3)
        assert all(f"PERSISTENT_FAIL_{suffix}" not in text for text in backend.seen)

        # Standalone lexicon run cannot downgrade already-FinBERT-scored articles
        store_check = PostgresSentimentStore(database_url)
        try:
            lex_pending_ids = {
                art.article_id
                for art in store_check.fetch_pending_articles(DEFAULT_LEXICON_VERSION, 50)
            }
            assert art_old not in lex_pending_ids
            assert art_upgrade not in lex_pending_ids
        finally:
            store_check.close()

        # Inspect persisted rows for our 3 test articles directly
        with psycopg.connect(dsn) as conn:
            rows = conn.execute(
                """
                SELECT article_id, model_version, label, confidence
                FROM finex.sentiment_scores
                WHERE article_id = ANY(%s)
                ORDER BY article_id ASC, model_version ASC
                """,
                (list(all_ids),),
            ).fetchall()

        assert rows == sorted(
            [
                (art_fail, fallback_ver, "negative", 0.0),
                (art_old, finbert.model_version, "positive", pytest.approx(0.91)),
                (art_upgrade, finbert.model_version, "positive", pytest.approx(0.91)),
                (art_upgrade, DEFAULT_LEXICON_VERSION, "positive", 0.0),
            ],
            key=lambda item: (item[0], item[1]),
        )
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute(
                "DELETE FROM finex.news_articles WHERE article_id = ANY(%s)",
                (list(all_ids),),
            )
