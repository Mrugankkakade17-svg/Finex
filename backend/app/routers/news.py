"""Read-only, user-independent market news and ticker sentiment routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from psycopg.rows import dict_row
from pydantic import BaseModel

from app.config.logging import logger
from app.config.settings import Settings, get_settings
from app.core.responses import APIResponse
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.sentiment_port import INFORMATIONAL_SENTIMENT_DISCLAIMER

router = APIRouter(prefix="/api/v1/news", tags=["News & Sentiment"])

SentimentLabel = Literal["positive", "negative", "neutral"]


class NewsSentiment(BaseModel):
    label: SentimentLabel
    model_version: str
    scored_at: datetime
    is_informational: Literal[True] = True
    disclaimer: str = INFORMATIONAL_SENTIMENT_DISCLAIMER


class NewsItem(BaseModel):
    article_id: str
    title: str
    summary: str | None
    url: str
    source: str
    ticker: str | None
    published_at: datetime
    sentiment: NewsSentiment | None


class NewsReadStore:
    """Read shared news articles and their latest informational sentiment scores."""

    def __init__(self, database_url: str, *, connect_timeout: int = 5) -> None:
        self._dsn = postgres_dsn(database_url)
        self._connect_timeout = connect_timeout

    def list_news(
        self,
        *,
        ticker: str | None,
        label: SentimentLabel | None,
        limit: int,
        offset: int,
        require_sentiment: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        normalized_ticker = ticker.strip().upper() if ticker else None
        conditions: list[str] = []
        parameters: list[object] = []
        if normalized_ticker is not None:
            conditions.append(
                "(a.ticker = %s OR (a.ticker IS NULL AND latest.ticker = %s AND a.article_id IN ("
                "SELECT st.article_id FROM finex.sentiment_scores AS st "
                "WHERE st.ticker = %s AND st.is_informational IS TRUE"
                ")))"
            )
            parameters.extend((normalized_ticker, normalized_ticker, normalized_ticker))
        if label is not None:
            conditions.append("latest.label = %s")
            parameters.append(label)
        if require_sentiment:
            conditions.append("latest.article_id IS NOT NULL")

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        from_clause = """
            FROM finex.news_articles AS a
            LEFT JOIN LATERAL (
                SELECT s.article_id, s.ticker, s.label, s.model_version, s.scored_at
                FROM finex.sentiment_scores AS s
                WHERE s.article_id = a.article_id
                  AND s.is_informational IS TRUE
                ORDER BY s.scored_at DESC,
                         CASE WHEN left(s.model_version, 8) = 'finbert:' THEN 0 ELSE 1 END ASC,
                         s.model_version DESC,
                         s.score_id ASC
                LIMIT 1
            ) AS latest ON TRUE
        """
        count_statement = f"SELECT count(*) AS total {from_clause} {where_clause}"
        statement = f"""
            SELECT a.article_id, a.title, a.summary, a.url, a.source,
                   COALESCE(a.ticker, latest.ticker) AS ticker,
                   a.published_at, latest.label AS sentiment_label,
                   latest.model_version AS sentiment_model_version,
                   latest.scored_at AS sentiment_scored_at
            {from_clause}
            {where_clause}
            ORDER BY a.published_at DESC, a.article_id ASC
            LIMIT %s OFFSET %s
        """

        with psycopg.connect(
            self._dsn,
            row_factory=dict_row,
            connect_timeout=self._connect_timeout,
        ) as connection:
            with connection.cursor() as cursor:
                cursor.execute(count_statement, tuple(parameters))
                count_row = cursor.fetchone()
                if count_row is None:
                    raise ValueError("News count query returned no result.")
                total = int(count_row["total"])
                cursor.execute(statement, (*parameters, limit, offset))
                rows = cursor.fetchall()
        return rows, total


def get_news_store(request: Request) -> NewsReadStore:
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        settings = get_settings()
    if settings.app_persistence != "postgresql" or not settings.app_database_url.strip():
        raise HTTPException(status_code=503, detail="News data is unavailable")
    try:
        return NewsReadStore(settings.app_database_url)
    except ValueError as exc:
        logger.warning("News store configuration is invalid (error_type=%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="News data is unavailable") from exc


def _serialize_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for row in rows:
        label = row["sentiment_label"]
        sentiment = (
            NewsSentiment(
                label=label,
                model_version=row["sentiment_model_version"],
                scored_at=row["sentiment_scored_at"],
            )
            if label is not None
            else None
        )
        item = NewsItem(
            article_id=row["article_id"],
            title=row["title"],
            summary=row["summary"],
            url=row["url"],
            source=row["source"],
            ticker=row["ticker"],
            published_at=row["published_at"],
            sentiment=sentiment,
        )
        items.append(item.model_dump(mode="json"))
    return items


def _page_data(
    rows: list[dict[str, Any]], total: int, *, page: int, page_size: int
) -> dict[str, Any]:
    return {
        "items": _serialize_items(rows),
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


def _read_page(
    request: Request,
    store: NewsReadStore,
    *,
    ticker: str | None,
    label: SentimentLabel | None,
    page: int,
    page_size: int,
    require_sentiment: bool,
):
    try:
        rows, total = store.list_news(
            ticker=ticker,
            label=label,
            limit=page_size,
            offset=(page - 1) * page_size,
            require_sentiment=require_sentiment,
        )
        data = _page_data(rows, total, page=page, page_size=page_size)
    except (psycopg.Error, OSError, ValueError) as exc:
        logger.warning("News query failed (error_type=%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="News data is unavailable") from exc
    return APIResponse.success(
        message="News retrieved",
        data=data,
        correlation_id=getattr(request.state, "correlation_id", "unknown"),
        data_status="CACHED",
    )


@router.get("", summary="List paginated market news")
def list_news(
    request: Request,
    ticker: str | None = Query(
        default=None,
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$",
    ),
    sentiment: SentimentLabel | None = Query(default=None),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    store: NewsReadStore = Depends(get_news_store),
):
    return _read_page(
        request,
        store,
        ticker=ticker.upper() if ticker else None,
        label=sentiment,
        page=page,
        page_size=page_size,
        require_sentiment=False,
    )


@router.get("/tickers/{ticker}/sentiment", summary="List paginated sentiment for a ticker")
def list_ticker_sentiment(
    request: Request,
    ticker: str = Path(
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$",
    ),
    sentiment: SentimentLabel | None = Query(default=None),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    store: NewsReadStore = Depends(get_news_store),
):
    return _read_page(
        request,
        store,
        ticker=ticker.upper(),
        label=sentiment,
        page=page,
        page_size=page_size,
        require_sentiment=True,
    )
