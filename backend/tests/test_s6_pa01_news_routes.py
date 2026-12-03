from datetime import datetime, timezone
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ports.sentiment_port import INFORMATIONAL_SENTIMENT_DISCLAIMER
from app.routers.news import NewsReadStore, get_news_store

_PUBLISHED_AT = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
_SCORED_AT = datetime(2026, 11, 20, 12, 5, tzinfo=timezone.utc)
_ARTICLE = {
    "article_id": "article-1",
    "title": "Company reports strong growth",
    "summary": "Quarterly revenue increased.",
    "url": "https://news.example/article-1",
    "source": "Example News",
    "ticker": "MSFT",
    "published_at": _PUBLISHED_AT,
    "sentiment_label": "positive",
    "sentiment_model_version": "lexicon:loughran-mcdonald-v1",
    "sentiment_scored_at": _SCORED_AT,
}


class FakeNewsStore:
    def __init__(
        self, rows: list[dict[str, Any]] | None = None, total: int | None = None
    ) -> None:
        self.rows = rows if rows is not None else [_ARTICLE]
        self.total = len(self.rows) if total is None else total
        self.query: dict[str, Any] | None = None

    def list_news(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        self.query = kwargs
        return self.rows, self.total


@pytest.fixture
def client():
    store = FakeNewsStore()
    app.dependency_overrides[get_news_store] = lambda: store
    with TestClient(app) as test_client:
        yield test_client, store
    app.dependency_overrides.pop(get_news_store, None)


def test_news_route_filters_and_paginates_shared_articles(client) -> None:
    test_client, store = client

    response = test_client.get(
        "/api/v1/news?ticker=msft&sentiment=positive&page=2&page_size=1"
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["page"] == 2
    assert data["page_size"] == 1
    assert data["total"] == 1
    assert data["total_pages"] == 1
    assert data["items"][0]["source"] == "Example News"
    assert data["items"][0]["published_at"] == _PUBLISHED_AT.isoformat().replace("+00:00", "Z")
    assert data["items"][0]["sentiment"] == {
        "label": "positive",
        "model_version": "lexicon:loughran-mcdonald-v1",
        "scored_at": _SCORED_AT.isoformat().replace("+00:00", "Z"),
        "is_informational": True,
        "disclaimer": INFORMATIONAL_SENTIMENT_DISCLAIMER,
    }
    assert store.query == {
        "ticker": "MSFT",
        "label": "positive",
        "limit": 1,
        "offset": 1,
        "require_sentiment": False,
    }


def test_ticker_sentiment_route_includes_only_precomputed_scores(client) -> None:
    test_client, store = client

    response = test_client.get("/api/v1/news/tickers/msft/sentiment?page=2&page_size=5")

    assert response.status_code == 200
    assert response.json()["data"]["items"][0]["sentiment"]["is_informational"] is True
    assert store.query == {
        "ticker": "MSFT",
        "label": None,
        "limit": 5,
        "offset": 5,
        "require_sentiment": True,
    }


def test_news_route_returns_empty_page_without_fabricated_items() -> None:
    store = FakeNewsStore(rows=[], total=0)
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


def test_news_route_rejects_unbounded_page_size(client) -> None:
    test_client, _store = client

    response = test_client.get("/api/v1/news?page_size=101")

    assert response.status_code == 422


def test_store_uses_bound_filters_and_pagination(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[tuple[str, tuple[object, ...]]] = []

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

    monkeypatch.setattr("app.routers.news.psycopg.connect", lambda *_args, **_kwargs: Connection())

    rows, total = NewsReadStore("postgresql://example/db").list_news(
        ticker="MSFT",
        label="positive",
        limit=10,
        offset=20,
        require_sentiment=True,
    )

    assert total == 1
    assert rows == [_ARTICLE]
    assert "upper(a.ticker) = %s" in statements[0][0]
    assert "latest.label = %s" in statements[0][0]
    assert statements[0][1] == ("MSFT", "positive")
    assert "LIMIT %s OFFSET %s" in statements[1][0]
    assert statements[1][1] == ("MSFT", "positive", 10, 20)
    assert "latest.article_id IS NOT NULL" in statements[1][0]


def test_news_route_surfaces_database_outage_as_unavailable() -> None:
    class BrokenStore(FakeNewsStore):
        def list_news(self, **_kwargs: Any) -> tuple[list[dict[str, Any]], int]:
            raise psycopg.OperationalError("database unavailable")

    app.dependency_overrides[get_news_store] = lambda: BrokenStore()
    try:
        response = TestClient(app).get("/api/v1/news")
    finally:
        app.dependency_overrides.pop(get_news_store, None)

    assert response.status_code == 503
    assert response.json()["detail"] == "News data is unavailable"
