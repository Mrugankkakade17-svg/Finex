"""Asynchronous news sentiment scoring job (S6-MI01).

Reads unscored market news articles from S6-MR02's ``finex.news_articles``
table, scores them outside the HTTP request path via ``SentimentPort``
(``ProsusAI/finbert`` when permitted and available, or the labelled
``LexiconSentimentAdapter`` fallback), and persists versioned informational
scores into S6-MR01's ``finex.sentiment_scores`` table.

Run from ``backend``:
    python -m app.jobs.score_sentiment
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Protocol, Sequence
from uuid import NAMESPACE_URL, uuid5

import psycopg

from app.adapters.sentiment import create_sentiment_adapter
from app.config.settings import Settings, get_settings
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.sentiment_port import (
    ALLOWED_SENTIMENT_LABELS,
    EmptySentimentInputError,
    ScoringMethod,
    SentimentError,
    SentimentInput,
    SentimentPort,
    SentimentResult,
    SentimentUnavailableError,
)

logger = logging.getLogger(__name__)

DEFAULT_BATCH_LIMIT = 200
LEXICON_PERSISTED_CONFIDENCE = 0.0
LEXICON_FALLBACK_PREFIX = "lexicon:fallback:"


class SentimentJobError(RuntimeError):
    """Unrecoverable initialization, configuration, or database outage error."""


@dataclass(frozen=True, slots=True)
class PendingArticle:
    """Minimal article projection fetched from ``finex.news_articles``."""

    article_id: str
    title: str
    summary: str | None
    source: str
    ticker: str | None
    published_at: datetime


@dataclass(frozen=True, slots=True)
class SentimentScoreRecord:
    """Validated row matching ``finex.sentiment_scores`` S6-MR01 schema."""

    score_id: str
    article_id: str
    ticker: str | None
    label: str
    confidence: float
    model_version: str
    is_informational: bool
    scored_at: datetime


@dataclass(frozen=True, slots=True)
class SentimentJobResult:
    """Operational summary of a single sentiment scoring job run."""

    scoring_method: ScoringMethod
    model_version: str
    articles_fetched: int
    articles_scored: int
    articles_persisted: int
    articles_skipped_duplicate: int
    articles_skipped_empty: int
    articles_failed: int
    dry_run: bool
    errors: tuple[str, ...]


class SentimentStore(Protocol):
    """Persistence boundary for reading pending articles and storing sentiment scores."""

    def fetch_pending_articles(self, model_version: str, limit: int) -> list[PendingArticle]:
        """Return articles requiring scoring for ``model_version``."""
        ...

    def save_score(self, record: SentimentScoreRecord) -> bool:
        """Persist one score atomically; return True if inserted, False if duplicate."""
        ...

    def close(self) -> None:
        """Release underlying database resources."""
        ...


FETCH_PENDING_SQL = """
    SELECT a.article_id, a.title, a.summary, a.source, a.ticker, a.published_at
    FROM finex.news_articles a
    WHERE NOT EXISTS (
        SELECT 1
        FROM finex.sentiment_scores s
        WHERE s.article_id = a.article_id
          AND (
              s.model_version = %s
              OR (%s LIKE 'finbert:%%' AND s.model_version = %s)
              OR (%s LIKE 'lexicon:%%' AND s.model_version LIKE 'finbert:%%')
          )
    )
    ORDER BY a.published_at DESC, a.article_id ASC
    LIMIT %s
"""

INSERT_SENTIMENT_SQL = """
    INSERT INTO finex.sentiment_scores (
        score_id, article_id, ticker, label, confidence,
        model_version, is_informational, scored_at
    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (article_id, model_version) DO NOTHING
"""


def fallback_model_version(primary_model_version: str) -> str:
    """Return a <=64-char lexicon version tag scoped to a failed FinBERT version.

    Distinguishes per-article FinBERT inference fallback outcomes from intentional
    standalone ``lexicon:*`` scores so subsequent FinBERT runs with the same active
    version do not retry and starve older pending articles, while standalone lexicon
    scores remain eligible for FinBERT upgrades.
    """
    cleaned = primary_model_version.strip()
    if not cleaned:
        raise ValueError("primary_model_version must be non-empty.")
    suffix_source = cleaned.removeprefix("finbert:") or "unknown"
    candidate = f"{LEXICON_FALLBACK_PREFIX}{suffix_source}"
    if len(candidate) <= 64:
        return candidate
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:12]
    max_body = 64 - len(LEXICON_FALLBACK_PREFIX) - 1 - len(digest)
    return f"{LEXICON_FALLBACK_PREFIX}{suffix_source[:max_body]}~{digest}"


def resolve_persisted_model_version(
    result: SentimentResult,
    *,
    active_model_version: str | None = None,
) -> str:
    """Resolve persisted DB model_version, preserving standalone vs fallback distinction."""
    if result.scoring_method == "lexicon":
        raw_target = result.metadata.get("fallback_for_model_version")
        if isinstance(raw_target, str) and raw_target.strip():
            return fallback_model_version(raw_target.strip())
        if active_model_version is not None and active_model_version.strip().startswith("finbert:"):
            return fallback_model_version(active_model_version.strip())
    return result.model_version.strip()


def deterministic_score_id(article_id: str, model_version: str) -> str:
    """Derive a stable primary key for ``(article_id, model_version)``."""
    return str(uuid5(NAMESPACE_URL, f"sentiment:{article_id}:{model_version}"))


def build_score_record(
    article: PendingArticle,
    result: SentimentResult,
    *,
    scored_at: datetime | None = None,
    active_model_version: str | None = None,
) -> SentimentScoreRecord:
    """Validate and convert an adapter SentimentResult into a persisted DB record.

    For probabilistic models (FinBERT), ``confidence`` carries the verified class
    probability in ``[0.0, 1.0]``. For lexicon scoring where no probabilistic
    confidence exists (``result.confidence is None``), ``0.0`` is stored alongside the
    explicit ``lexicon:*`` ``model_version`` to satisfy the non-null schema constraint
    without fabricating probability claims.
    """
    if result.article_id != article.article_id.strip():
        raise ValueError("SentimentResult.article_id does not match source article_id.")
    if result.label not in ALLOWED_SENTIMENT_LABELS:
        raise ValueError(f"Unsupported sentiment label: {result.label!r}")
    if result.is_informational is not True:
        raise ValueError("SentimentScoreRecord must remain informational-only.")
    model_version = resolve_persisted_model_version(
        result,
        active_model_version=active_model_version,
    )
    if not model_version or len(model_version) > 64:
        raise ValueError("model_version must be non-empty and at most 64 characters.")

    if result.scoring_method == "finbert":
        if result.confidence is None:
            raise ValueError("FinBERT result must provide a finite probability confidence.")
        persisted_confidence = float(result.confidence)
    else:
        persisted_confidence = (
            float(result.confidence)
            if result.confidence is not None
            else LEXICON_PERSISTED_CONFIDENCE
        )

    if (
        not math.isfinite(persisted_confidence)
        or persisted_confidence < 0.0
        or persisted_confidence > 1.0
    ):
        raise ValueError(
            f"confidence must be finite and within [0.0, 1.0], got {persisted_confidence!r}"
        )

    ts = scored_at or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    ticker = article.ticker.strip().upper()[:32] if isinstance(article.ticker, str) else None
    if ticker == "":
        ticker = None

    return SentimentScoreRecord(
        score_id=deterministic_score_id(article.article_id.strip(), model_version),
        article_id=article.article_id.strip(),
        ticker=ticker,
        label=result.label,
        confidence=persisted_confidence,
        model_version=model_version,
        is_informational=True,
        scored_at=ts.astimezone(timezone.utc),
    )


class PostgresSentimentStore:
    """PostgreSQL store managing per-article committed transactions and resource cleanup."""

    def __init__(self, database_url: str) -> None:
        self._dsn = postgres_dsn(database_url)
        try:
            # Use autocommit=True so read queries do not leave an outer transaction open
            # and each `with self._connection.transaction():` commits or rolls back atomically.
            self._connection: Any = psycopg.connect(self._dsn, autocommit=True)
        except Exception as exc:
            raise SentimentJobError(
                f"PostgreSQL connection unavailable: {type(exc).__name__}"
            ) from exc

    def fetch_pending_articles(self, model_version: str, limit: int) -> list[PendingArticle]:
        fallback_version = (
            fallback_model_version(model_version) if model_version.startswith("finbert:") else ""
        )
        with self._connection.cursor() as cursor:
            cursor.execute(
                FETCH_PENDING_SQL,
                (model_version, model_version, fallback_version, model_version, limit),
            )
            rows = cursor.fetchall()
        articles: list[PendingArticle] = []
        for row in rows:
            articles.append(
                PendingArticle(
                    article_id=row[0],
                    title=row[1],
                    summary=row[2],
                    source=row[3],
                    ticker=row[4],
                    published_at=row[5],
                )
            )
        return articles

    def save_score(self, record: SentimentScoreRecord) -> bool:
        """Persist inside an isolated committed transaction; roll back cleanly on failure."""
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    INSERT_SENTIMENT_SQL,
                    (
                        record.score_id,
                        record.article_id,
                        record.ticker,
                        record.label,
                        record.confidence,
                        record.model_version,
                        record.is_informational,
                        record.scored_at,
                    ),
                )
                return bool(cursor.rowcount)

    def close(self) -> None:
        if getattr(self, "_connection", None) is not None:
            self._connection.close()
            self._connection = None


def _validate_article(article: Any) -> PendingArticle:
    if not isinstance(article, PendingArticle):
        raise ValueError(f"Malformed article object: {type(article).__name__}")
    if not isinstance(article.article_id, str) or not article.article_id.strip():
        raise ValueError("Article is missing a valid article_id.")
    if not isinstance(article.title, str):
        raise ValueError("Article title must be a string.")
    if article.summary is not None and not isinstance(article.summary, str):
        raise ValueError("Article summary must be a string or None.")
    if article.ticker is not None and not isinstance(article.ticker, str):
        raise ValueError("Article ticker must be a string or None.")
    return article


def _resolve_database_url(settings: Settings) -> str:
    if settings.app_persistence != "postgresql":
        raise SentimentJobError("Sentiment scoring job requires APP_PERSISTENCE=postgresql.")
    database_url = settings.app_database_url.strip()
    if not database_url:
        raise SentimentJobError("APP_DATABASE_URL or DATABASE_URL is required for scoring.")
    return database_url


def run_sentiment_scoring_job(
    *,
    settings: Settings | None = None,
    adapter: SentimentPort | None = None,
    store: SentimentStore | None = None,
    store_factory: Callable[[str], SentimentStore] | None = None,
    limit: int = DEFAULT_BATCH_LIMIT,
    dry_run: bool = False,
) -> SentimentJobResult:
    """Fetch pending news articles, score informational sentiment, and persist results."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise SentimentJobError("limit must be a positive integer.")

    active_settings = settings or get_settings()
    active_adapter = adapter or create_sentiment_adapter(execution_context="job")

    prepare = getattr(active_adapter, "prepare", None)
    if callable(prepare):
        try:
            prepare()
        except SentimentError as exc:
            raise SentimentJobError(str(exc)) from exc

    try:
        active_method = active_adapter.scoring_method
        active_version = active_adapter.model_version
    except SentimentUnavailableError as exc:
        raise SentimentJobError(str(exc)) from exc

    owned_store: SentimentStore | None = None
    active_store = store
    if active_store is None:
        database_url = _resolve_database_url(active_settings)
        factory = store_factory or PostgresSentimentStore
        try:
            owned_store = factory(database_url)
            active_store = owned_store
        except SentimentJobError:
            raise
        except Exception as exc:
            raise SentimentJobError(
                f"Failed to initialize sentiment store: {type(exc).__name__}"
            ) from exc

    scored = 0
    persisted = 0
    skipped_duplicate = 0
    skipped_empty = 0
    failed = 0
    errors: list[str] = []

    try:
        try:
            pending_articles = active_store.fetch_pending_articles(active_version, limit)
        except Exception as exc:
            raise SentimentJobError(
                f"Failed to fetch pending articles: {type(exc).__name__}"
            ) from exc

        fetched = len(pending_articles)
        logger.info(
            "Sentiment job started: method=%s version=%s pending=%d dry_run=%s",
            active_method,
            active_version,
            fetched,
            dry_run,
        )

        for raw_article in pending_articles:
            article_ref = getattr(raw_article, "article_id", "unknown")
            try:
                article = _validate_article(raw_article)
                sentiment_input = SentimentInput(
                    article_id=article.article_id.strip(),
                    title=article.title,
                    summary=article.summary,
                    source=article.source,
                    ticker=article.ticker,
                    published_at=article.published_at,
                )
                result = active_adapter.score(sentiment_input)
                record = build_score_record(
                    article,
                    result,
                    active_model_version=active_version,
                )
            except EmptySentimentInputError as exc:
                skipped_empty += 1
                logger.info(
                    "Skipping empty article_id=%s (%s)",
                    article_ref,
                    type(exc).__name__,
                )
                continue
            except Exception as exc:
                failed += 1
                err_tag = f"{article_ref}: {type(exc).__name__}"
                errors.append(err_tag)
                logger.warning("Sentiment scoring failed for article_id=%s (%s)", article_ref, exc)
                continue

            scored += 1
            if dry_run:
                continue

            try:
                inserted = active_store.save_score(record)
                if inserted:
                    persisted += 1
                else:
                    skipped_duplicate += 1
            except Exception as exc:
                failed += 1
                err_tag = f"{article.article_id}: persist:{type(exc).__name__}"
                errors.append(err_tag)
                logger.warning(
                    "Failed persisting sentiment score for article_id=%s (%s)",
                    article.article_id,
                    type(exc).__name__,
                )

        summary = SentimentJobResult(
            scoring_method=active_method,
            model_version=active_version,
            articles_fetched=fetched,
            articles_scored=scored,
            articles_persisted=persisted,
            articles_skipped_duplicate=skipped_duplicate,
            articles_skipped_empty=skipped_empty,
            articles_failed=failed,
            dry_run=dry_run,
            errors=tuple(errors),
        )
        logger.info(
            "Sentiment job completed: method=%s version=%s fetched=%d scored=%d "
            "persisted=%d duplicate=%d empty=%d failed=%d",
            summary.scoring_method,
            summary.model_version,
            summary.articles_fetched,
            summary.articles_scored,
            summary.articles_persisted,
            summary.articles_skipped_duplicate,
            summary.articles_skipped_empty,
            summary.articles_failed,
        )
        return summary
    finally:
        if owned_store is not None:
            owned_store.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.jobs.score_sentiment",
        description="Score pending FinEx market news articles asynchronously (informational only).",
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "finbert", "lexicon"),
        default=None,
        help="Override SENTIMENT_PROVIDER ('auto', 'finbert', or 'lexicon').",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_BATCH_LIMIT,
        help="Maximum pending articles to process in this run (default: 200).",
    )
    parser.add_argument(
        "--no-fallback",
        action="store_true",
        help="Disable labelled lexicon fallback when FinBERT is unavailable.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Score pending articles without writing rows to finex.sentiment_scores.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    try:
        adapter = create_sentiment_adapter(
            provider=args.provider,
            execution_context="job",
            allow_lexicon_fallback=False if args.no_fallback else None,
        )
        result = run_sentiment_scoring_job(
            adapter=adapter,
            limit=args.limit,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        logger.error("Sentiment scoring job aborted: %s", exc)
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc)}, sort_keys=True))
        return 1

    print(json.dumps(asdict(result), sort_keys=True))
    return 1 if result.articles_failed > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
