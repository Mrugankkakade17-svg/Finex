from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from app.auth.jwt_handler import create_access_token
from app.config.settings import Settings
from app.main import app
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.sentiment_port import INFORMATIONAL_SENTIMENT_DISCLAIMER
from app.routers.news import NewsReadStore, get_news_store

_PUBLISHED_AT = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
_SCORED_AT = datetime(2026, 11, 20, 12, 5, tzinfo=timezone.utc)


def _row(
    article_id: str,
    *,
    ticker: str | None = "MSFT",
    sentiment_ticker: str | None = None,
    published_at: datetime = _PUBLISHED_AT,
    sentiment_label: str | None = "positive",
    sentiment_model_version: str | None = "lexicon:loughran-mcdonald-v1",
    sentiment_scored_at: datetime | None = _SCORED_AT,
    is_informational: bool = True,
) -> dict[str, Any]:
    return {
        "article_id": article_id,
        "title": f"Headline {article_id}",
        "summary": "Quarterly revenue update.",
        "url": f"https://news.example/{article_id}",
        "source": "Example News",
        "ticker": ticker,
        "sentiment_ticker": sentiment_ticker,
        "published_at": published_at,
        "sentiment_label": sentiment_label,
        "sentiment_model_version": sentiment_model_version,
        "sentiment_scored_at": sentiment_scored_at,
        "is_informational": is_informational,
    }


_ARTICLE = _row("article-1")


class FakeNewsStore:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows if rows is not None else [_ARTICLE]
        self.queries: list[dict[str, Any]] = []

    @property
    def query(self) -> dict[str, Any] | None:
        return self.queries[-1] if self.queries else None

    def list_news(
        self,
        *,
        ticker: str | None,
        label: str | None,
        limit: int,
        offset: int,
        require_sentiment: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        self.queries.append(
            {
                "ticker": ticker,
                "label": label,
                "limit": limit,
                "offset": offset,
                "require_sentiment": require_sentiment,
            }
        )
        normalized_ticker = ticker.strip().upper() if ticker else None
        projected: list[dict[str, Any]] = []
        for item in self.rows:
            is_info = item.get("is_informational", True) is True
            effective_label = item["sentiment_label"] if is_info else None
            effective_model = item["sentiment_model_version"] if is_info else None
            effective_scored_at = item["sentiment_scored_at"] if is_info else None
            row_ticker = item.get("ticker")
            sent_ticker = item.get("sentiment_ticker") if is_info else None
            effective_ticker = row_ticker or sent_ticker

            if normalized_ticker is not None:
                direct_match = (
                    isinstance(row_ticker, str) and row_ticker.upper() == normalized_ticker
                )
                sentiment_match = (
                    row_ticker is None
                    and isinstance(sent_ticker, str)
                    and sent_ticker.upper() == normalized_ticker
                    and effective_label is not None
                )
                if not (direct_match or sentiment_match):
                    continue
            if label is not None and effective_label != label:
                continue
            if require_sentiment and effective_label is None:
                continue

            projected.append(
                {
                    "article_id": item["article_id"],
                    "title": item["title"],
                    "summary": item["summary"],
                    "url": item["url"],
                    "source": item["source"],
                    "ticker": effective_ticker,
                    "published_at": item["published_at"],
                    "sentiment_label": effective_label,
                    "sentiment_model_version": effective_model,
                    "sentiment_scored_at": effective_scored_at,
                }
            )

        projected.sort(key=lambda r: r["article_id"])
        projected.sort(key=lambda r: r["published_at"], reverse=True)
        total = len(projected)
        return projected[offset : offset + limit], total


@pytest.fixture
def client():
    rows = [
        _row(
            "article-1",
            ticker="MSFT",
            published_at=_PUBLISHED_AT + timedelta(hours=3),
            sentiment_label="positive",
        ),
        _row(
            "article-2",
            ticker="MSFT",
            published_at=_PUBLISHED_AT + timedelta(hours=2),
            sentiment_label="positive",
        ),
        _row(
            "article-3",
            ticker="MSFT",
            published_at=_PUBLISHED_AT + timedelta(hours=1),
            sentiment_label="positive",
        ),
        _row(
            "article-4",
            ticker="MSFT",
            published_at=_PUBLISHED_AT,
            sentiment_label=None,
            sentiment_model_version=None,
            sentiment_scored_at=None,
        ),
        _row(
            "article-5",
            ticker="MSFT",
            published_at=_PUBLISHED_AT - timedelta(hours=1),
            sentiment_label="negative",
        ),
        _row(
            "article-6",
            ticker="AAPL",
            published_at=_PUBLISHED_AT + timedelta(hours=4),
            sentiment_label="positive",
        ),
    ]
    store = FakeNewsStore(rows=rows)
    app.dependency_overrides[get_news_store] = lambda: store
    with TestClient(app) as test_client:
        yield test_client, store
    app.dependency_overrides.pop(get_news_store, None)


def test_news_route_filters_and_paginates_shared_articles(client) -> None:
    test_client, store = client

    page1 = test_client.get("/api/v1/news?ticker=msft&sentiment=positive&page=1&page_size=2")
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["meta"]["dataStatus"] == "CACHED"
    data1 = body1["data"]
    assert data1["page"] == 1
    assert data1["page_size"] == 2
    assert data1["total"] == 3
    assert data1["total_pages"] == 2
    assert [item["article_id"] for item in data1["items"]] == ["article-1", "article-2"]
    assert data1["items"][0]["source"] == "Example News"
    assert data1["items"][0]["published_at"] == (
        _PUBLISHED_AT + timedelta(hours=3)
    ).isoformat().replace("+00:00", "Z")
    assert data1["items"][0]["sentiment"] == {
        "label": "positive",
        "model_version": "lexicon:loughran-mcdonald-v1",
        "scored_at": _SCORED_AT.isoformat().replace("+00:00", "Z"),
        "is_informational": True,
        "disclaimer": INFORMATIONAL_SENTIMENT_DISCLAIMER,
    }
    assert store.query == {
        "ticker": "MSFT",
        "label": "positive",
        "limit": 2,
        "offset": 0,
        "require_sentiment": False,
    }

    page2 = test_client.get("/api/v1/news?ticker=msft&sentiment=positive&page=2&page_size=2")
    assert page2.status_code == 200
    data2 = page2.json()["data"]
    assert data2["page"] == 2
    assert data2["total"] == 3
    assert data2["total_pages"] == 2
    assert [item["article_id"] for item in data2["items"]] == ["article-3"]

    page3 = test_client.get("/api/v1/news?ticker=msft&sentiment=positive&page=3&page_size=2")
    assert page3.status_code == 200
    data3 = page3.json()["data"]
    assert data3 == {
        "items": [],
        "page": 3,
        "page_size": 2,
        "total": 3,
        "total_pages": 2,
    }


def test_news_route_includes_unscored_and_non_informational_articles_with_null_sentiment() -> None:
    rows = [
        _row(
            "article-unscored",
            ticker="NVDA",
            sentiment_label=None,
            sentiment_model_version=None,
            sentiment_scored_at=None,
        ),
        _row(
            "article-non-info",
            ticker="NVDA",
            published_at=_PUBLISHED_AT - timedelta(minutes=10),
            sentiment_label="positive",
            is_informational=False,
        ),
    ]
    store = FakeNewsStore(rows=rows)
    app.dependency_overrides[get_news_store] = lambda: store
    try:
        test_client = TestClient(app)
        news_response = test_client.get("/api/v1/news?ticker=nvda")
        sentiment_response = test_client.get("/api/v1/news/tickers/nvda/sentiment")
    finally:
        app.dependency_overrides.pop(get_news_store, None)

    assert news_response.status_code == 200
    items = news_response.json()["data"]["items"]
    assert len(items) == 2
    assert items[0]["article_id"] == "article-unscored"
    assert items[0]["sentiment"] is None
    assert items[1]["article_id"] == "article-non-info"
    assert items[1]["sentiment"] is None

    assert sentiment_response.status_code == 200
    assert sentiment_response.json()["data"] == {
        "items": [],
        "page": 1,
        "page_size": 20,
        "total": 0,
        "total_pages": 0,
    }


def test_ticker_sentiment_route_paginates_and_orders_deterministically() -> None:
    tie_time = _PUBLISHED_AT + timedelta(hours=2)
    rows = [
        _row("art-b", ticker="MSFT", published_at=tie_time, sentiment_label="positive"),
        _row("art-a", ticker="MSFT", published_at=tie_time, sentiment_label="neutral"),
        _row(
            "art-newest",
            ticker="MSFT",
            published_at=tie_time + timedelta(hours=1),
            sentiment_label="negative",
        ),
        _row(
            "art-unscored",
            ticker="MSFT",
            published_at=tie_time + timedelta(hours=2),
            sentiment_label=None,
            sentiment_model_version=None,
            sentiment_scored_at=None,
        ),
        _row(
            "art-null-ticker",
            ticker=None,
            sentiment_ticker="MSFT",
            published_at=tie_time - timedelta(hours=1),
            sentiment_label="positive",
        ),
    ]
    store = FakeNewsStore(rows=rows)
    app.dependency_overrides[get_news_store] = lambda: store
    try:
        test_client = TestClient(app)
        page1 = test_client.get("/api/v1/news/tickers/msft/sentiment?page=1&page_size=2")
        page2 = test_client.get("/api/v1/news/tickers/msft/sentiment?page=2&page_size=2")
        page3 = test_client.get("/api/v1/news/tickers/msft/sentiment?page=3&page_size=2")
    finally:
        app.dependency_overrides.pop(get_news_store, None)

    assert page1.status_code == 200
    assert page1.json()["meta"]["dataStatus"] == "CACHED"
    data1 = page1.json()["data"]
    assert data1["total"] == 4
    assert data1["total_pages"] == 2
    assert [item["article_id"] for item in data1["items"]] == ["art-newest", "art-a"]
    assert data1["items"][0]["sentiment"] == {
        "label": "negative",
        "model_version": "lexicon:loughran-mcdonald-v1",
        "scored_at": _SCORED_AT.isoformat().replace("+00:00", "Z"),
        "is_informational": True,
        "disclaimer": INFORMATIONAL_SENTIMENT_DISCLAIMER,
    }
    assert store.queries[0] == {
        "ticker": "MSFT",
        "label": None,
        "limit": 2,
        "offset": 0,
        "require_sentiment": True,
    }

    assert page2.status_code == 200
    data2 = page2.json()["data"]
    assert [item["article_id"] for item in data2["items"]] == ["art-b", "art-null-ticker"]
    assert data2["items"][1]["ticker"] == "MSFT"

    assert page3.status_code == 200
    assert page3.json()["data"] == {
        "items": [],
        "page": 3,
        "page_size": 2,
        "total": 4,
        "total_pages": 2,
    }


def test_news_route_returns_empty_page_without_fabricated_items() -> None:
    store = FakeNewsStore(rows=[])
    app.dependency_overrides[get_news_store] = lambda: store
    try:
        response = TestClient(app).get("/api/v1/news")
    finally:
        app.dependency_overrides.pop(get_news_store, None)

    assert response.status_code == 200
    assert response.json()["data"] == {
        "items": [],
        "page": 1,
        "page_size": 20,
        "total": 0,
        "total_pages": 0,
    }


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/news?sentiment=bullish",
        "/api/v1/news?page=0",
        "/api/v1/news?page=10001",
        "/api/v1/news?page_size=0",
        "/api/v1/news?page_size=101",
        "/api/v1/news?ticker=-BAD",
        "/api/v1/news/tickers/msft/sentiment?sentiment=bullish",
        "/api/v1/news/tickers/msft/sentiment?page=0",
        "/api/v1/news/tickers/msft/sentiment?page=10001",
        "/api/v1/news/tickers/msft/sentiment?page_size=0",
        "/api/v1/news/tickers/msft/sentiment?page_size=101",
        "/api/v1/news/tickers/-BAD/sentiment",
        "/api/v1/news/tickers/BAD%20TICKER/sentiment",
    ],
)
def test_news_and_ticker_sentiment_reject_invalid_parameters(client, path: str) -> None:
    test_client, _store = client

    response = test_client.get(path)

    assert response.status_code == 422


def test_store_uses_bound_filters_model_tiebreak_and_connect_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    statements: list[tuple[str, tuple[object, ...]]] = []
    connect_calls: list[dict[str, Any]] = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, statement: str, parameters: tuple[object, ...]) -> None:
            statements.append((statement, parameters))

        def fetchone(self) -> dict[str, int]:
            return {"total": 1}

        def fetchall(self) -> list[dict[str, Any]]:
            return [_ARTICLE]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self) -> Cursor:
            return Cursor()

    def fake_connect(*args: Any, **kwargs: Any) -> Connection:
        connect_calls.append({"args": args, "kwargs": kwargs})
        return Connection()

    monkeypatch.setattr("app.routers.news.psycopg.connect", fake_connect)

    rows, total = NewsReadStore("postgresql://example/db").list_news(
        ticker="msft",
        label="positive",
        limit=10,
        offset=20,
        require_sentiment=True,
    )

    assert total == 1
    assert rows == [_ARTICLE]
    assert connect_calls[0]["kwargs"]["connect_timeout"] == 5
    count_sql, count_params = statements[0]
    page_sql, page_params = statements[1]
    assert "a.ticker = %s" in count_sql
    assert "a.ticker IS NULL" in count_sql
    assert "finex.sentiment_scores AS st" in count_sql
    assert "st.ticker = %s" in count_sql
    assert "left(s.model_version, 8) = 'finbert:' THEN 0 ELSE 1 END ASC" in count_sql
    assert "COALESCE(a.ticker, latest.ticker) AS ticker" in page_sql
    assert "latest.label = %s" in page_sql
    assert "latest.article_id IS NOT NULL" in page_sql
    assert "ORDER BY a.published_at DESC, a.article_id ASC" in page_sql
    assert count_params == ("MSFT", "MSFT", "MSFT", "positive")
    assert page_params == ("MSFT", "MSFT", "MSFT", "positive", 10, 20)


def test_get_news_store_rejects_non_postgres_blank_or_invalid_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides.pop(get_news_store, None)
    original_settings = app.state.settings
    monkeypatch.setattr("app.routers.news.get_settings", lambda: app.state.settings)
    test_client = TestClient(app)

    try:
        for bad_settings in (
            Settings(app_persistence="sqlite", app_database_url="", local_app_enabled=False),
            Settings(app_persistence="postgresql", app_database_url="   ", local_app_enabled=False),
            Settings(
                app_persistence="postgresql",
                app_database_url="sqlite:///not-postgres.db",
                local_app_enabled=False,
            ),
        ):
            app.state.settings = bad_settings
            for url in ("/api/v1/news", "/api/v1/news/tickers/MSFT/sentiment"):
                response = test_client.get(url)
                assert response.status_code == 503
                assert response.json()["detail"] == "News data is unavailable"
    finally:
        app.state.settings = original_settings


@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/news",
        "/api/v1/news/tickers/MSFT/sentiment",
    ],
)
def test_news_routes_surface_database_outage_or_timeout_as_503(url: str) -> None:
    class BrokenStore(FakeNewsStore):
        def list_news(self, **_kwargs: Any) -> tuple[list[dict[str, Any]], int]:
            raise psycopg.OperationalError("connection timeout expired")

    app.dependency_overrides[get_news_store] = lambda: BrokenStore()
    try:
        response = TestClient(app).get(url)
    finally:
        app.dependency_overrides.pop(get_news_store, None)

    assert response.status_code == 503
    assert response.json()["detail"] == "News data is unavailable"


def test_news_routes_return_identical_responses_for_user_a_and_user_b(client) -> None:
    test_client, _store = client
    token_a = create_access_token(
        {"sub": "101", "user_id": 101, "roles": ["user"]},
        expires_delta=timedelta(hours=1),
    )
    token_b = create_access_token(
        {"sub": "202", "user_id": 202, "roles": ["user"]},
        expires_delta=timedelta(hours=1),
    )

    for url in ("/api/v1/news?ticker=msft", "/api/v1/news/tickers/msft/sentiment"):
        anon = test_client.get(url)
        user_a = test_client.get(url, headers={"Authorization": f"Bearer {token_a}"})
        user_b = test_client.get(url, headers={"Authorization": f"Bearer {token_b}"})
        assert anon.status_code == 200
        assert user_a.status_code == 200
        assert user_b.status_code == 200
        assert user_a.json()["data"] == anon.json()["data"]
        assert user_b.json()["data"] == user_a.json()["data"]


@pytest.mark.postgres
def test_news_routes_and_read_store_against_real_postgres() -> None:
    load_dotenv()
    database_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        pytest.skip("APP_DATABASE_URL or DATABASE_URL is required for PostgreSQL coverage")

    run_id = uuid4().hex[:8]
    ticker = f"S6P{run_id.upper()}"
    base_published = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
    base_scored = datetime(2026, 11, 21, 13, 0, tzinfo=timezone.utc)

    art_newest_null_ticker = f"s6pa01-{run_id}-a-newest"
    art_tie_a = f"s6pa01-{run_id}-b-tie-a"
    art_tie_b = f"s6pa01-{run_id}-c-tie-b"
    art_non_info = f"s6pa01-{run_id}-d-noninfo"
    art_unscored = f"s6pa01-{run_id}-e-unscored"
    inserted_ids = [
        art_newest_null_ticker,
        art_tie_a,
        art_tie_b,
        art_non_info,
        art_unscored,
    ]

    with psycopg.connect(postgres_dsn(database_url), connect_timeout=5) as conn:
        with conn.cursor() as cur:
            for article_id, art_ticker, pub_at in (
                # NULL article ticker per S6-MR02 ingestion, ticker lives on sentiment_scores.
                (art_newest_null_ticker, None, base_published + timedelta(hours=3)),
                # Exact tie on published_at -> article_id ASC puts b-tie-a before c-tie-b.
                (art_tie_a, ticker, base_published + timedelta(hours=2)),
                (art_tie_b, ticker, base_published + timedelta(hours=2)),
                (art_non_info, ticker, base_published + timedelta(hours=1)),
                (art_unscored, ticker, base_published),
            ):
                cur.execute(
                    """
                    INSERT INTO finex.news_articles (
                        article_id, url, url_hash, title, summary, source, ticker, published_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        article_id,
                        f"https://news.example/{article_id}",
                        f"{article_id:0<64}"[:64],
                        f"Title {article_id}",
                        "PostgreSQL integration article.",
                        "Postgres Wire",
                        art_ticker,
                        pub_at,
                    ),
                )

            scores = (
                # Older lexicon score + tied FinBERT vs lexicon on latest timestamp: FinBERT wins!
                (
                    f"score-{run_id}-1",
                    art_newest_null_ticker,
                    ticker,
                    "negative",
                    0.5,
                    "lexicon:older-v1",
                    True,
                    base_scored,
                ),
                (
                    f"score-{run_id}-2",
                    art_newest_null_ticker,
                    ticker,
                    "neutral",
                    0.6,
                    "lexicon:loughran-mcdonald-v1",
                    True,
                    base_scored + timedelta(minutes=10),
                ),
                (
                    f"score-{run_id}-3",
                    art_newest_null_ticker,
                    ticker,
                    "positive",
                    0.92,
                    "finbert:ProsusAI/finbert",
                    True,
                    base_scored + timedelta(minutes=10),
                ),
                # Non-informational row must never leak as latest informational sentiment.
                (
                    f"score-{run_id}-4",
                    art_newest_null_ticker,
                    ticker,
                    "negative",
                    0.99,
                    "finbert:ProsusAI/finbert-noninfo",
                    False,
                    base_scored + timedelta(minutes=30),
                ),
                (
                    f"score-{run_id}-5",
                    art_tie_a,
                    ticker,
                    "positive",
                    0.85,
                    "finbert:ProsusAI/finbert",
                    True,
                    base_scored,
                ),
                (
                    f"score-{run_id}-6",
                    art_tie_b,
                    ticker,
                    "negative",
                    0.80,
                    "finbert:ProsusAI/finbert",
                    True,
                    base_scored,
                ),
                (
                    f"score-{run_id}-7",
                    art_non_info,
                    ticker,
                    "positive",
                    0.95,
                    "finbert:ProsusAI/finbert",
                    False,
                    base_scored,
                ),
            )
            for row_values in scores:
                cur.execute(
                    """
                    INSERT INTO finex.sentiment_scores (
                        score_id, article_id, ticker, label, confidence,
                        model_version, is_informational, scored_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    row_values,
                )

    original_settings = app.state.settings
    app.dependency_overrides.pop(get_news_store, None)
    app.state.settings = Settings(
        app_persistence="postgresql",
        app_database_url=database_url,
        local_app_enabled=False,
    )
    try:
        store = NewsReadStore(database_url)
        direct_rows, direct_total = store.list_news(
            ticker=ticker, label=None, limit=10, offset=0, require_sentiment=False
        )
        assert direct_total == 5
        assert [r["article_id"] for r in direct_rows] == inserted_ids
        assert direct_rows[0]["ticker"] == ticker
        assert direct_rows[0]["sentiment_model_version"] == "finbert:ProsusAI/finbert"
        assert direct_rows[0]["sentiment_label"] == "positive"

        test_client = TestClient(app)

        # GET /api/v1/news includes scored, non-informational (None), and unscored (None)
        all_news = test_client.get(f"/api/v1/news?ticker={ticker}&page=1&page_size=10")
        assert all_news.status_code == 200
        assert all_news.json()["meta"]["dataStatus"] == "CACHED"
        all_items = all_news.json()["data"]["items"]
        assert [item["article_id"] for item in all_items] == inserted_ids
        assert all_items[0]["ticker"] == ticker
        assert all_items[0]["sentiment"]["model_version"] == "finbert:ProsusAI/finbert"
        assert all_items[0]["sentiment"]["is_informational"] is True
        assert all_items[3]["sentiment"] is None
        assert all_items[4]["sentiment"] is None

        # Label filter
        pos_news = test_client.get(f"/api/v1/news?ticker={ticker}&sentiment=positive")
        assert pos_news.status_code == 200
        assert [item["article_id"] for item in pos_news.json()["data"]["items"]] == [
            art_newest_null_ticker,
            art_tie_a,
        ]

        # GET /api/v1/news/tickers/{ticker}/sentiment: require_sentiment=True & pagination
        sent_p1 = test_client.get(f"/api/v1/news/tickers/{ticker}/sentiment?page=1&page_size=2")
        sent_p2 = test_client.get(f"/api/v1/news/tickers/{ticker}/sentiment?page=2&page_size=2")
        sent_p3 = test_client.get(f"/api/v1/news/tickers/{ticker}/sentiment?page=3&page_size=2")
        assert sent_p1.status_code == 200
        assert sent_p1.json()["meta"]["dataStatus"] == "CACHED"
        d1 = sent_p1.json()["data"]
        assert d1["total"] == 3
        assert d1["total_pages"] == 2
        assert [item["article_id"] for item in d1["items"]] == [
            art_newest_null_ticker,
            art_tie_a,
        ]

        assert sent_p2.status_code == 200
        d2 = sent_p2.json()["data"]
        assert [item["article_id"] for item in d2["items"]] == [art_tie_b]

        assert sent_p3.status_code == 200
        assert sent_p3.json()["data"] == {
            "items": [],
            "page": 3,
            "page_size": 2,
            "total": 3,
            "total_pages": 2,
        }
    finally:
        app.state.settings = original_settings
        with psycopg.connect(postgres_dsn(database_url), connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM finex.news_articles WHERE article_id = ANY(%s)",
                    (inserted_ids,),
                )
