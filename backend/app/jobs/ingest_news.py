"""Fetch configured RSS feeds and persist articles once by canonical URL hash.

Run with ``python -m app.jobs.ingest_news`` from ``backend``. Configure feeds
with ``NEWS_RSS_FEEDS=Reuters=https://example.test/rss,https://example.test/atom``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import asdict, dataclass
from uuid import NAMESPACE_URL, uuid5

import psycopg

from app.config.settings import Settings, get_settings
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.news_provider import (
    NewsArticle,
    NewsFeed,
    NewsProvider,
    RSSNewsProvider,
    configured_feeds,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NewsIngestResult:
    """Counts and feed errors from a single ingestion run."""

    feeds_configured: int
    feeds_succeeded: int
    articles_seen: int
    articles_inserted: int
    feed_errors: tuple[str, ...]


def canonicalize_url(url: str) -> str:
    """Normalize harmless URL variations while retaining query semantics."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("Article URL must be an absolute HTTP(S) URL")
    host = parts.hostname.lower()
    if ":" in host:  # IPv6 addresses need brackets in a URL authority.
        host = f"[{host}]"
    if parts.port and not (
        (parts.scheme.lower() == "http" and parts.port == 80)
        or (parts.scheme.lower() == "https" and parts.port == 443)
    ):
        host = f"{host}:{parts.port}"
    path = parts.path or "/"
    return urlunsplit((parts.scheme.lower(), host, path, parts.query, ""))


def article_url_hash(url: str) -> str:
    """Return the deterministic SHA-256 key stored by the MR01 migration."""
    return hashlib.sha256(canonicalize_url(url).encode("utf-8")).hexdigest()


def write_articles(database_url: str, articles: list[NewsArticle]) -> int:
    """Insert articles atomically; a repeated URL hash never creates a duplicate."""
    if not articles:
        return 0
    statement = """
        INSERT INTO finex.news_articles (
            article_id, url, url_hash, title, summary, source, ticker, published_at
        ) VALUES (%s, %s, %s, %s, %s, %s, NULL, %s)
        ON CONFLICT (url_hash) DO NOTHING
    """
    inserted = 0
    with psycopg.connect(postgres_dsn(database_url)) as connection:
        with connection.cursor() as cursor:
            for article in articles:
                canonical_url = canonicalize_url(article.url)
                url_hash = article_url_hash(canonical_url)
                article_id = str(uuid5(NAMESPACE_URL, canonical_url))
                cursor.execute(
                    statement,
                    (
                        article_id,
                        canonical_url,
                        url_hash,
                        article.title,
                        article.summary,
                        article.source,
                        article.published_at,
                    ),
                )
                inserted += cursor.rowcount
    return inserted


def run_news_ingest_job(
    *,
    settings: Settings | None = None,
    feeds: list[NewsFeed] | None = None,
    provider: NewsProvider | None = None,
    writer=None,
) -> NewsIngestResult:
    """Fetch and persist each configured feed, isolating errors to that feed."""
    active_settings = settings or get_settings()
    feed_list = feeds if feeds is not None else configured_feeds(os.getenv("NEWS_RSS_FEEDS"))
    if not feed_list:
        raise RuntimeError("Configure at least one feed with NEWS_RSS_FEEDS.")
    database_url = active_settings.app_database_url.strip()
    if not database_url:
        raise RuntimeError("APP_DATABASE_URL or DATABASE_URL is required for news ingestion.")

    fetcher = provider or RSSNewsProvider()
    persist = writer or write_articles
    succeeded = 0
    seen = 0
    inserted = 0
    errors: list[str] = []
    for feed in feed_list:
        try:
            articles = fetcher.fetch(feed)
            seen += len(articles)
            inserted += persist(database_url, articles)
            succeeded += 1
        except Exception as exc:
            logger.exception("News feed failed for source %s", feed.source)
            errors.append(f"{feed.source}: {type(exc).__name__}")
    return NewsIngestResult(
        feeds_configured=len(feed_list),
        feeds_succeeded=succeeded,
        articles_seen=seen,
        articles_inserted=inserted,
        feed_errors=tuple(errors),
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    result = run_news_ingest_job()
    print(json.dumps(asdict(result), sort_keys=True))
    if result.feed_errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
