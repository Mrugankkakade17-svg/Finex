"""RSS and Atom news feed provider used by the S6 news ingestion job."""

from __future__ import annotations

import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Protocol
from urllib.parse import urljoin, urlparse


@dataclass(frozen=True, slots=True)
class NewsFeed:
    """A configured feed and the stable display name stored as its source."""

    source: str
    url: str


@dataclass(frozen=True, slots=True)
class NewsArticle:
    """Normalized, provider-independent market news article."""

    url: str
    title: str
    summary: str | None
    source: str
    published_at: datetime


class NewsProvider(Protocol):
    """Port for fetching normalized articles from one feed."""

    def fetch(self, feed: NewsFeed) -> list[NewsArticle]: ...


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(element: ET.Element, *names: str) -> str | None:
    wanted = {name.lower() for name in names}
    for child in element.iter():
        if child is element or _local_name(child.tag) not in wanted:
            continue
        value = "".join(child.itertext()).strip()
        if value:
            return value
    return None


def _article_url(element: ET.Element, feed_url: str) -> str | None:
    links = [child for child in element if _local_name(child.tag) == "link"]

    # Atom links without rel are alternate links by definition. Prefer them over
    # self/enclosure links, and resolve relative references against the feed URL.
    for child in links:
        href = child.attrib.get("href", "").strip()
        rel = child.attrib.get("rel", "alternate").strip().lower()
        if href and rel == "alternate":
            return urljoin(feed_url, href)

    # RSS links usually carry the URL as element text rather than an href.
    for child in links:
        value = "".join(child.itertext()).strip()
        if value:
            return urljoin(feed_url, value)

    # RSS GUIDs are identifiers, not necessarily URLs. Only accept an explicit
    # HTTP(S) permalink; resolving an opaque value against the feed creates a
    # misleading URL that appears to be an article link.
    guid_element = next(
        (child for child in element if _local_name(child.tag) == "guid"),
        None,
    )
    if guid_element is not None:
        is_permalink = guid_element.attrib.get("isPermaLink", "true").strip().lower()
        guid = "".join(guid_element.itertext()).strip()
        parsed_guid = urlparse(guid)
        if (
            is_permalink != "false"
            and parsed_guid.scheme.lower() in {"http", "https"}
            and parsed_guid.hostname
        ):
            return guid
    return None


def _published_at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class RSSNewsProvider:
    """Fetch and parse RSS 2.0 or Atom feeds with bounded network timeouts."""

    def __init__(self, *, timeout_seconds: float = 10.0, max_bytes: int = 5_000_000) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes

    def fetch(self, feed: NewsFeed) -> list[NewsArticle]:
        parsed_url = urlparse(feed.url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise ValueError("RSS feed URL must be an absolute HTTP(S) URL")
        request = urllib.request.Request(
            feed.url,
            headers={
                "User-Agent": "FinExNewsIngest/1.0",
                "Accept": ("application/rss+xml, application/atom+xml, application/xml, text/xml"),
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            payload = response.read(self.max_bytes + 1)
        if len(payload) > self.max_bytes:
            raise ValueError("RSS feed exceeds the configured size limit")
        root = ET.fromstring(payload)
        elements = [
            element for element in root.iter() if _local_name(element.tag) in {"item", "entry"}
        ]
        articles: list[NewsArticle] = []
        for element in elements:
            title = _child_text(element, "title")
            url = _article_url(element, feed.url)
            published_value = _child_text(element, "pubdate", "published", "date")
            if published_value is None:
                published_value = _child_text(element, "updated")
            published = _published_at(published_value)
            if not title or not url or not published:
                continue
            article_url = urlparse(url)
            if article_url.scheme not in {"http", "https"} or not article_url.netloc:
                continue
            summary = _child_text(element, "description", "summary", "content:encoded", "content")
            articles.append(
                NewsArticle(
                    url=url,
                    title=title,
                    summary=summary,
                    source=feed.source.strip() or parsed_url.hostname or "RSS",
                    published_at=published,
                )
            )
        return articles


def configured_feeds(value: str | None) -> list[NewsFeed]:
    """Parse NEWS_RSS_FEEDS as comma-separated ``source=https://...`` entries."""
    feeds: list[NewsFeed] = []
    for entry in (value or "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        source, separator, url = entry.partition("=")
        if not separator:
            url = source
            source = urlparse(url).hostname or "RSS"
        source, url = source.strip(), url.strip()
        if not source or not url or re.search(r"[\r\n]", source + url):
            raise ValueError("Each NEWS_RSS_FEEDS entry must be source=HTTP(S)-URL or URL")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid RSS feed URL for source {source!r}")
        feeds.append(NewsFeed(source=source, url=url))
    return feeds

