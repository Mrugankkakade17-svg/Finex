from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO

import pytest

from app.config.settings import Settings
from app.jobs.ingest_news import (
    article_url_hash,
    canonicalize_url,
    run_news_ingest_job,
    write_articles,
)
from app.ports.news_provider import NewsArticle, NewsFeed, RSSNewsProvider, configured_feeds


def _settings() -> Settings:
    return Settings(app_persistence="postgresql", app_database_url="postgresql://example/db")


def test_canonical_url_and_hash_ignore_fragment_host_case_and_default_port() -> None:
    first = "HTTPS://News.Example:443/story?id=7#top"
    second = "https://news.example/story?id=7#comments"

    assert canonicalize_url(first) == "https://news.example/story?id=7"
    assert article_url_hash(first) == article_url_hash(second)


def test_canonical_url_preserves_ipv6_brackets() -> None:
    assert canonicalize_url("https://[2001:db8::1]:443/story#top") == "https://[2001:db8::1]/story"


def test_canonical_url_rejects_non_http_urls() -> None:
    with pytest.raises(ValueError, match="HTTP"):
        canonicalize_url("file:///tmp/story")


def test_configured_feeds_accept_named_and_unnamed_urls() -> None:
    assert configured_feeds("Reuters=https://news.example/rss,https://wire.example/atom") == [
        NewsFeed("Reuters", "https://news.example/rss"),
        NewsFeed("wire.example", "https://wire.example/atom"),
    ]


def test_configured_feeds_reject_invalid_url() -> None:
    with pytest.raises(ValueError, match="Invalid RSS feed URL"):
        configured_feeds("Reuters=javascript:alert(1)")


def test_rss_provider_normalizes_source_and_publication_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"""<rss><channel><item><title>Markets rise</title>
      <link>https://news.example/story#section</link><description>Daily update</description>
      <pubDate>Mon, 02 Mar 2026 09:30:00 -0500</pubDate></item></channel></rss>"""
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(payload),
    )

    result = RSSNewsProvider().fetch(NewsFeed("Wire", "https://news.example/rss"))

    assert result == [
        NewsArticle(
            url="https://news.example/story#section",
            title="Markets rise",
            summary="Daily update",
            source="Wire",
            published_at=datetime(2026, 3, 2, 14, 30, tzinfo=timezone.utc),
        )
    ]


def test_atom_provider_handles_namespaces_and_skips_incomplete_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"""<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Valid</title><link href="https://news.example/valid"/>
      <updated>2026-03-02T10:00:00-04:00</updated><summary>Summary</summary></entry>
      <entry><title>Missing date</title><link href="https://news.example/missing"/></entry>
    </feed>"""
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(payload),
    )

    result = RSSNewsProvider().fetch(NewsFeed("AtomWire", "https://news.example/atom"))

    assert len(result) == 1
    assert result[0].published_at == datetime(2026, 3, 2, 14, 0, tzinfo=timezone.utc)


def test_atom_provider_prefers_published_over_updated_and_normalizes_utc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"""<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Publication timestamp</title>
      <link href="https://news.example/story"/>
      <published>2026-03-02T10:00:00-04:00</published>
      <updated>2026-03-02T15:00:00Z</updated></entry>
    </feed>"""
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(payload),
    )

    result = RSSNewsProvider().fetch(NewsFeed("AtomWire", "https://news.example/atom"))

    assert len(result) == 1
    assert result[0].published_at == datetime(2026, 3, 2, 14, 0, tzinfo=timezone.utc)


def test_atom_provider_prefers_relative_alternate_over_self_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"""<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Relative link</title>
      <link rel="self" href="https://news.example/feeds/market.xml"/>
      <link rel="alternate" href="../stories/1"/>
      <updated>2026-03-02T10:00:00Z</updated></entry>
    </feed>"""
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(payload),
    )

    result = RSSNewsProvider().fetch(NewsFeed("AtomWire", "https://news.example/feeds/market.xml"))

    assert len(result) == 1
    assert result[0].url == "https://news.example/stories/1"


def test_atom_provider_treats_link_without_rel_as_alternate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"""<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Default alternate</title>
      <link href="/stories/2"/>
      <updated>2026-03-02T10:00:00Z</updated></entry>
    </feed>"""
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(payload),
    )

    result = RSSNewsProvider().fetch(NewsFeed("AtomWire", "https://news.example/feeds/market.xml"))

    assert len(result) == 1
    assert result[0].url == "https://news.example/stories/2"


@pytest.mark.parametrize(
    "guid",
    [
        "<guid>story-123</guid>",
        '<guid isPermaLink="false">https://news.example/story</guid>',
    ],
)
def test_rss_provider_skips_entry_without_link_or_permalink_guid(
    monkeypatch: pytest.MonkeyPatch, guid: str
) -> None:
    payload = f"""<rss><channel><item><title>Unlinked entry</title>{guid}
      <pubDate>Mon, 02 Mar 2026 09:30:00 +0000</pubDate></item></channel></rss>""".encode()
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(payload),
    )

    result = RSSNewsProvider().fetch(NewsFeed("Wire", "https://news.example/rss"))

    assert result == []


def test_provider_rejects_invalid_feed_url_before_network() -> None:
    with pytest.raises(ValueError, match="HTTP"):
        RSSNewsProvider().fetch(NewsFeed("Bad", "ftp://news.example/rss"))


def test_ingest_rerun_inserts_no_duplicate_urls() -> None:
    article = NewsArticle(
        url="https://news.example/story#one",
        title="Story",
        summary=None,
        source="Wire",
        published_at=datetime(2026, 3, 2, tzinfo=timezone.utc),
    )
    seen_hashes: set[str] = set()

    class Provider:
        def fetch(self, _feed: NewsFeed) -> list[NewsArticle]:
            return [article]

    def writer(_database_url: str, articles: list[NewsArticle]) -> int:
        inserted = 0
        for item in articles:
            key = article_url_hash(item.url)
            if key not in seen_hashes:
                seen_hashes.add(key)
                inserted += 1
        return inserted

    kwargs = {
        "settings": _settings(),
        "feeds": [NewsFeed("Wire", "https://news.example/rss")],
        "provider": Provider(),
        "writer": writer,
    }
    first = run_news_ingest_job(**kwargs)
    second = run_news_ingest_job(**kwargs)

    assert first.articles_inserted == 1
    assert second.articles_seen == 1
    assert second.articles_inserted == 0
    assert len(seen_hashes) == 1


def test_ingest_isolates_feed_errors_and_reports_partial_success() -> None:
    class Provider:
        def fetch(self, feed: NewsFeed) -> list[NewsArticle]:
            if feed.source == "broken":
                raise TimeoutError
            return []

    result = run_news_ingest_job(
        settings=_settings(),
        feeds=[
            NewsFeed("broken", "https://news.example/bad"),
            NewsFeed("ok", "https://news.example/ok"),
        ],
        provider=Provider(),
        writer=lambda _url, _articles: 0,
    )

    assert result.feeds_configured == 2
    assert result.feeds_succeeded == 1
    assert result.feed_errors == ("broken: TimeoutError",)


def test_ingest_requires_at_least_one_feed() -> None:
    with pytest.raises(RuntimeError, match="NEWS_RSS_FEEDS"):
        run_news_ingest_job(settings=_settings(), feeds=[])


def test_database_writer_uses_unique_hash_conflict_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[str] = []
    rowcounts = iter((1, 0))

    class Cursor:
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, statement, _parameters):
            statements.append(statement)
            self.rowcount = next(rowcounts)

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return Cursor()

    monkeypatch.setattr("app.jobs.ingest_news.psycopg.connect", lambda _url: Connection())
    article = NewsArticle(
        url="https://news.example/story",
        title="Story",
        summary=None,
        source="Wire",
        published_at=datetime(2026, 3, 2, tzinfo=timezone.utc),
    )

    inserted = write_articles("postgresql://example/db", [article, article])

    assert inserted == 1
    assert len(statements) == 2
    assert all("ON CONFLICT (url_hash) DO NOTHING" in sql for sql in statements)
    assert all("finex.news_articles" in sql for sql in statements)


def test_rss_feed_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.ports.news_provider.urllib.request.urlopen",
        lambda *_args, **_kwargs: BytesIO(b"x" * 11),
    )
    with pytest.raises(ValueError, match="size limit"):
        RSSNewsProvider(max_bytes=10).fetch(NewsFeed("Wire", "https://news.example/rss"))
